"""The only running service needed for the single-node deployment."""
import argparse
import asyncio
from collections import defaultdict, deque
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3

from aiohttp import ClientSession, web
from dotenv import load_dotenv

from .ai import Language, basic_block, local_line
from .hub import Hub
from .push import Push
from .store import Store, Problem, digest, encode, now, password_hash

WEB = Path(__file__).resolve().parent.parent / "web"
LOG = logging.getLogger(__name__)


def field(body, key, maximum, minimum=1):
    value = body.get(key)
    if isinstance(value, str) and key != "password":
        value = value.strip()
    if not isinstance(value, str) or not minimum <= len(value) <= maximum:
        raise Problem(400, f"{key.capitalize()} must be {minimum}–{maximum} characters.")
    return value


async def body(request):
    try:
        data = await request.json()
        if isinstance(data,dict):
            return data
    except (ValueError, UnicodeError):
        pass
    raise Problem(400,"Send a JSON object.")


def cursor(request):
    value = request.query.get("since","0")
    if not re.fullmatch("[0-9]{1,18}",value):
        raise Problem(400,"since must be a non-negative integer.")
    return int(value)


def bearer(request):
    scheme, _, token = request.headers.get("Authorization","").partition(" ")
    return token if scheme.lower() == "bearer" else ""


@web.middleware
async def errors(request, handler):
    try:
        if request.match_info.get("id","demo") != "demo":
            raise Problem(404,"Match not found.")
        response = await handler(request)
    except Problem as err:
        response = web.json_response({"error":str(err)},status=err.status)
    except web.HTTPException as err:
        response = web.json_response({"error":err.reason},status=err.status)
    if not response.prepared:
        response.headers.update({
            "X-Content-Type-Options":"nosniff",
            "Referrer-Policy":"no-referrer",
            "Content-Security-Policy":"default-src 'self'; connect-src 'self' ws: wss:; object-src 'none'; base-uri 'none'",
            "Cache-Control":"no-store" if request.path.startswith("/api") else "no-cache",
        })
    return response


class Service:
    def __init__(self, path, interval, warmup, autoplay):
        self.store = Store(path, interval, warmup)
        self.hub = Hub(self.store)
        self.push = Push(self.store,Path(path).parent)
        self.autoplay = autoplay
        self.budgets = defaultdict(deque)
        self.hash_slots = asyncio.Semaphore(3)

    async def lifecycle(self, app):
        async with ClientSession() as session:
            self.ai = Language(session, self.store)
            await self.hub.start()
            if self.autoplay:
                self.hub.spawn(self.simulator())
                self.hub.spawn(self.refresh_commentary_pool())
            yield
            self.store.db.close()

    def limit(self, address, action, maximum):
        times = self.budgets[(address, action)]
        ts = now()
        while times and times[0] <= ts - 60000:
            times.popleft()
        if len(times) >= maximum:
            raise Problem(429,"Too many requests. Please try again in a minute.")
        times.append(ts)
        if len(self.budgets)>5000:
            self.budgets = defaultdict(deque,{k:v for k,v in self.budgets.items() if v and v[-1]>ts-60000})

    def step(self, force=False):
        result = self.store.tick(force)
        if not result:
            return None
        ball, state = result
        self.hub.notify()  # DB is committed, no LLM or Redis round trip on the live path
        if ball["inningsEnd"]:
            self.hub.spawn(self.recap(ball,state["cards"][-1]))
        if ball["wicket"]:
            self.hub.spawn(self.push.wicket(ball))
        return ball

    async def simulator(self):
        while True:
            try:
                self.step()
            except sqlite3.OperationalError:
                LOG.exception("Simulator database unavailable. Retrying.")
            await asyncio.sleep(.05)

    async def refresh_commentary_pool(self, retry_attempts=6, retry_delay=15, spacing=8):
        if not self.store.commentary_pool_refresh_due():
            return
        self.store.mark_commentary_pool_attempt()
        labels = ("0","1","2","3","4","6","W","Wd","Nb")
        refreshed = 0
        for attempt in range(retry_attempts):
            missing = [label for label in labels
                       if self.store.commentary_pool_count(label) < 12]
            if not missing:
                break
            attempted = 0
            for label in missing:
                if self.store.commentary_pool_count(label) >= 12:
                    continue
                lines = await self.ai.commentary_pool(label)
                attempted += 1
                if lines:
                    before = self.store.commentary_pool_count(label)
                    self.store.save_commentary_pool_lines(label, lines)
                    refreshed += max(0, self.store.commentary_pool_count(label) - before)
                if attempted < len(missing):
                    await asyncio.sleep(spacing)
            if attempted and any(self.store.commentary_pool_count(label) < 12
                                  for label in labels):
                if attempt + 1 < retry_attempts:
                    await asyncio.sleep(retry_delay)
        if refreshed:
            self.store.mark_commentary_pool_refresh()

    async def recap(self, ball, card):
        game, innings = ball["gameId"],ball["innings"]
        summary = await self.ai.summary(card,self.store.innings_balls(game,innings))
        self.store.save_summary(game,innings,summary)
        self.hub.notify(dict(type="summary",gameId=game,innings=innings,summary=summary))

    async def health(self, request):
        self.store.db.execute("SELECT 1").fetchone()
        return web.json_response({"status":"ok"})

    async def auth(self, request):
        self.limit(request.remote,"auth",60)
        data = await body(request)
        email = field(data,"email",254).casefold()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise Problem(400,"Enter a valid email address.")
        signup = request.match_info["action"] == "signup"
        password = field(data,"password",128,8 if signup else 1)
        user = self.store.db.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone()
        if signup:
            name = field(data,"name",32)
            if basic_block(name):
                raise Problem(422,"Choose another display name.")
        async with self.hash_slots:
            saved = user["password"] if user and not signup else None
            hashed = await asyncio.to_thread(password_hash,password,saved)
        if signup:
            try:
                self.store.db.execute("INSERT INTO users(email,name,password,role) VALUES(?,?,?,'fan')",
                                      (email,name,hashed))
            except sqlite3.IntegrityError:
                raise Problem(409,"That email already has an account. Sign in instead.") from None
            user = self.store.db.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone()
        elif not user or not secrets.compare_digest(user["password"],hashed):
            raise Problem(401,"Incorrect email or password.")
        return web.json_response(self.store.new_session(user),status=201 if signup else 200)

    async def logout(self, request):
        self.store.db.execute("DELETE FROM sessions WHERE digest=?",(digest(bearer(request)),))
        return web.json_response({"ok":True})

    async def matches(self, request):
        state = self.store.snapshot()
        state.update(state["cards"][-1])
        state["over"] = state["thisOver"][-1]["over"] if state["thisOver"] else 0
        state["teams"] = ["India","Australia"]
        state["status"] = "live"
        return web.json_response(dict(matches=[state]))

    async def snapshot(self, request):
        s = self.store.snapshot()
        recent = self.store.balls(max(0,s["seq"]-270),s["seq"],270)
        recent = [b for b in recent if b["gameId"] == s["gameId"]]
        last = self.store.db.execute("""SELECT game,innings,data FROM summaries
            ORDER BY game DESC,innings DESC LIMIT 1""").fetchone()
        summary = dict(gameId=last[0],innings=last[1],**json.loads(last[2])) if last else None
        return web.json_response(dict(match=s,balls=recent,chat=self.store.messages(),
                                 leaderboard=self.store.board(),pushKey=self.push.public,
                                 ai=self.ai.enabled,summary=summary))

    async def balls(self, request):
        since, high = cursor(request), self.store.state()["seq"]
        response = web.StreamResponse(headers={"Content-Type":"application/json","Cache-Control":"no-store"})
        await response.prepare(request)
        await response.write(b'{"balls":[')
        prefix = ""
        while since < high:
            batch = self.store.balls(since,high)
            await response.write((prefix + ",".join(map(encode,batch))).encode())
            since = batch[-1]["seq"]
            prefix = ","
            await asyncio.sleep(0)
        await response.write_eof(b"]}")
        return response

    async def websocket(self, request):
        if request.query.get("matchId") != "demo":
            raise Problem(404, "Match not found.")
        return await self.hub.socket(request,cursor(request))

    async def predictions(self, request):
        user = self.store.actor(bearer(request))
        if request.method == "GET":
            return web.json_response(dict(predictions=self.store.picks(user["id"]),user=user))
        pick = self.store.predict(user["id"],await body(request))
        self.hub.notify(dict(type="leaderboard",leaderboard=self.store.board()))
        return web.json_response(dict(prediction=pick),status=201)

    async def leaderboard(self, request):
        return web.json_response(dict(leaderboard=self.store.board()))

    async def chat(self, request):
        if request.method == "GET":
            return web.json_response(dict(messages=self.store.messages()))
        user = self.store.actor(bearer(request))
        text = field(await body(request),"text",280)
        self.store.check_rate(user["id"],now())
        blocked = await self.ai.blocked(text)
        if blocked:
            raise Problem(422, "Keep it friendly. That message wasn’t posted.")
        message = self.store.chat(user,text)
        self.hub.notify(message)
        return web.json_response(message,status=201)

    async def ask(self, request):
        self.limit(request.remote,"ask",90)
        question = field(await body(request),"question",300)
        state = self.store.state()
        seq = state["seq"]
        latest = self.store.balls(seq-1,seq) if seq else [None]
        answer = await self.ai.answer(question,state,latest[0])
        return web.json_response(dict(answer=answer,seq=seq))

    async def simulate(self, request):
        if self.store.actor(bearer(request))["role"] != "admin":
            raise Problem(403,"Admin role required.")
        ball = self.step(force=True)
        return web.json_response(dict(ball,commentary=local_line(ball),commentarySource="local"))

    async def subscription(self, request):
        self.limit(request.remote,"push",30)
        self.push.register(await body(request),request.method == "DELETE")
        return web.json_response({"ok":True})

    async def static(self, request):
        filename = request.match_info.get("file","index.html")
        path = WEB / filename
        if not path.is_file() or path.parent != WEB:
            raise Problem(404,"File not found.")
        return web.FileResponse(path)


def create_app(path, interval=2500, warmup=0, autoplay=True):
    svc = Service(path,interval,warmup,autoplay)
    app = web.Application(middlewares=[errors], client_max_size=8192)
    app.cleanup_ctx.append(svc.lifecycle)
    app.on_shutdown.append(lambda app: svc.hub.stop())
    app.router.add_get("/api/health",svc.health)
    app.router.add_post("/api/auth/{action:signup|login}",svc.auth)
    app.router.add_post("/api/auth/logout",svc.logout)
    app.router.add_get("/api/matches",svc.matches)
    app.router.add_get("/ws",svc.websocket)
    base = "/api/matches/{id}/"
    for method, names in [("GET","balls snapshot chat predictions leaderboard"),
                          ("POST","predictions chat ask simulate subscription"),
                          ("DELETE","subscription")]:
        for name in names.split():
            app.router.add_route(method,base+name,getattr(svc,name))
    app.router.add_get("/",svc.static)
    app.router.add_get(r"/{file:[a-zA-Z0-9_.-]+}",svc.static)
    return app, svc


def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--strictPort",action="store_true",help=argparse.SUPPRESS)
    parser.add_argument("--host",default=os.getenv("HOST","0.0.0.0"))
    parser.add_argument("--port",type=int,default=int(os.getenv("PORT","8000")))
    args = parser.parse_args()
    warmup = 0 if os.getenv("LLM_URL") else 45
    app, svc = create_app(os.getenv("DB_PATH","data/live.sqlite"),warmup=warmup)
    # A public signup can never claim an administrator's reserved email.
    email, password = os.getenv("ADMIN_EMAIL"),os.getenv("ADMIN_PASSWORD")
    if email or password:
        if not email or not password or len(password)<12:
            raise SystemExit("Set both ADMIN_EMAIL and a unique ADMIN_PASSWORD of 12+ characters.")
        email = email.strip().casefold()
        svc.store.db.execute("""INSERT OR IGNORE INTO users(email,name,password,role)
                             VALUES(?, 'Match admin', ?, 'admin')""",(email,password_hash(password)))
        if svc.store.db.execute("SELECT role FROM users WHERE email=?",(email,)).fetchone()[0] != "admin":
            raise SystemExit("Existing fan address. Configure a separate admin email.")
    web.run_app(app,host=args.host,port=args.port,access_log=None)


if __name__ == "__main__":
    main()
