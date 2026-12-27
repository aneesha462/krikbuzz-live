"""SQLite is the source of truth. Every write transaction is short and contains no await."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import secrets
import sqlite3
import time
from datetime import datetime, timezone

from .ai import local_line
from .game import advance, BUCKETS, new_game, next_pick, points


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def now():
    return time.time_ns() // 1_000_000


def encode(obj):
    return json.dumps(obj, separators=(",",":"), ensure_ascii=False)


def password_hash(password, stored=None):
    salt = bytes.fromhex(stored.split(".")[0]) if stored else secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64*1024*1024)
    return salt.hex() + "." + key.hex()


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Store:
    def __init__(self, path, interval=2500, warmup=0):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.interval = interval
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA busy_timeout=1500")
        self.db.executescript(Path(__file__).with_name("schema.sql").read_text())
        with self.transaction():
            created = self.db.execute("INSERT OR IGNORE INTO matches VALUES ('demo',?,0)",
                                      (encode(new_game()),)).rowcount
            if created:
                start = now()
                for i in range(warmup, 0, -1):
                    self._append(start - (i-1)*interval)

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def state(self):
        return json.loads(self.db.execute("SELECT state FROM matches WHERE id='demo'").fetchone()[0])

    def snapshot(self):
        state = self.state()
        state.update(nextPrediction=next_pick(state), intervalMs=self.interval, serverTime=now())
        return state

    def tick(self, force=False, outcome=None):
        with self.transaction():
            ts = now()
            due = self.db.execute("SELECT due FROM matches WHERE id='demo'").fetchone()[0]
            if not force and ts < due:
                return None
            return self._append(ts, outcome)

    def _append(self, ts, outcome=None):
        state = self.state()
        ball = advance(state, ts, outcome)
        gid, inn, over = ball["gameId"], ball["innings"], ball["over"]
        commentary, source = self.commentary_pool_line(ball["label"], ball["seq"])
        self.db.execute("INSERT INTO balls VALUES ('demo',?,?,?,?,?,?)",
                        (ball["seq"],gid,inn,encode(ball),commentary,source))
        self.db.execute("UPDATE matches SET state=?,due=? WHERE id='demo'",
                        (encode(state),ts+self.interval))
        if ball["overEnd"]:
            total = ball["overRuns"]
            self.db.executemany("""UPDATE predictions SET points=?,actual=?
                WHERE match_id='demo' AND game=? AND innings=? AND over=? AND bucket=? AND points IS NULL""",
                [(points(b,total),total,gid,inn,over,b) for b in BUCKETS])
        if ball["inningsEnd"]:
            self.db.execute("""UPDATE predictions SET void=1 WHERE match_id='demo'
                AND game=? AND innings=? AND over>?""",(gid,inn,over))
        return ball, state

    def balls(self, since, until, limit=256):
        rows = self.db.execute("""SELECT payload,commentary,source FROM balls
            WHERE match_id='demo' AND seq>? AND seq<=? ORDER BY seq LIMIT ?""",
            (since,until,limit)).fetchall()
        return [dict(json.loads(r[0]),commentary=r[1],commentarySource=r[2]) for r in rows]

    def innings_balls(self, game, innings):
        rows = self.db.execute("""SELECT payload FROM balls
            WHERE match_id='demo' AND game=? AND innings=? ORDER BY seq""",(game,innings))
        return [json.loads(row[0]) for row in rows]

    def save_summary(self, gid, innings, recap):
        with self.transaction():
            self.db.execute("INSERT OR REPLACE INTO summaries VALUES('demo',?,?,?)",
                            (gid, innings, encode(recap)))
            s = self.state()
            if s["gameId"] == gid:
                s["cards"][innings-1]["summary"] = recap
                self.db.execute("UPDATE matches SET state=? WHERE id='demo'", (encode(s),))

    def predict(self, uid, data):
        if (type(data.get("innings")) is not int or type(data.get("over")) is not int
                or data.get("bucket") not in BUCKETS):
            raise Problem(400,"Use an integer innings and over, and a valid runs bucket.")
        with self.transaction():
            target = next_pick(self.state())
            if (any(data.get(k) != target[k] for k in ("innings","over"))
                    or data.get("gameId",target["gameId"]) != target["gameId"]):
                raise Problem(409, "That over is closed. Pick the next available over.")
            try:
                self.db.execute("""INSERT INTO predictions(match_id,game,innings,over,user_id,bucket)
                    VALUES('demo',?,?,?,?,?)""",
                    (target["gameId"], target["innings"], target["over"], uid, data["bucket"]))
            except sqlite3.IntegrityError:
                raise Problem(409, "You already made a prediction for that over.") from None
        return dict(target,bucket=data["bucket"],points=None,actual=None,void=0)

    def board(self):
        return [dict(row) for row in self.db.execute("""SELECT user_id AS userId,name,
            coalesce(sum(points),0) AS points,count(points) AS played,coalesce(sum(points=10),0) AS correct
            FROM predictions JOIN users ON user_id=users.id WHERE match_id='demo' AND void=0
            GROUP BY user_id ORDER BY points DESC,correct DESC,user_id LIMIT 100""")]

    def picks(self, uid):
        return [dict(row) for row in self.db.execute("""SELECT game AS gameId, innings,over,bucket,points,actual,void
            FROM predictions WHERE user_id=? AND match_id='demo'
            ORDER BY game DESC,innings DESC,over DESC LIMIT 30""",(uid,))]

    def new_session(self, user):
        token = secrets.token_urlsafe(32)
        self.db.execute("DELETE FROM sessions WHERE expires<=?",(now(),))
        self.db.execute("INSERT INTO sessions VALUES(?,?,?)",
                        (digest(token),user["id"],now()+7*86400000))
        return dict(token=token,user={k:user[k] for k in ("id","name","email","role")})

    def actor(self, token):
        row = self.db.execute("""SELECT id,email,name,role FROM users JOIN sessions ON id=user_id
            WHERE digest=? AND expires>?""",(digest(token),now())).fetchone()
        if not row:
            raise Problem(401,"Sign in to continue.")
        return dict(row)

    def check_rate(self, uid, ts):
        count = self.db.execute("SELECT COUNT(*) FROM chat WHERE user_id=? AND timestamp>?",
                                (uid,ts-10000)).fetchone()[0]
        if count >= 5:
            raise Problem(429, "Only 5 messages every 10 seconds. Try again shortly.")

    def chat(self, user, text):
        with self.transaction():
            ts = now()
            self.check_rate(user["id"],ts)
            mid = self.db.execute("INSERT INTO chat(match_id,user_id,text,timestamp) VALUES('demo',?,?,?)",
                                  (user["id"],text,ts)).lastrowid
        return dict(id=mid,type="chat",userId=user["id"],name=user["name"],text=text,timestamp=ts)

    def messages(self):
        return [dict(row,type="chat") for row in self.db.execute("""SELECT chat.id,user_id AS userId,
            users.name,text,timestamp FROM chat JOIN users ON users.id=user_id
            WHERE match_id='demo' ORDER BY chat.id DESC LIMIT 60""")][::-1]

    def llm_acquire_request(self, priority, amount=1, daily_budget=400,
                            chat_ask_reserve=250, summary_daily_limit=4):
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self.transaction():
            rows = self.db.execute(
                "SELECT priority,requests FROM llm_usage WHERE day=?", (day,)
            ).fetchall()
            counts = {row["priority"]: row["requests"] for row in rows}
            total = sum(counts.values())
            if priority == "commentary" and total + amount > daily_budget - chat_ask_reserve:
                return False
            if priority == "summary" and counts.get("summary", 0) + amount > summary_daily_limit:
                return False
            if total + amount > daily_budget:
                return False
            requests = counts.get(priority, 0) + amount
            self.db.execute(
                """INSERT INTO llm_usage(day,priority,requests) VALUES(?,?,?)
                   ON CONFLICT(day,priority) DO UPDATE SET requests=?""",
                (day, priority, requests, requests),
            )
            return True

    def llm_usage_total(self):
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        row = self.db.execute(
            "SELECT coalesce(sum(requests),0) FROM llm_usage WHERE day=?", (day,)
        ).fetchone()
        return row[0]

    def commentary_pool_line(self, label, seq):
        row = self.db.execute(
            """SELECT line FROM llm_commentary_pool
               WHERE match_id='demo' AND label=? AND source='model'
               ORDER BY last_used_seq ASC,created_at ASC,line ASC LIMIT 1""",
            (label,),
        ).fetchone()
        if not row:
            return local_line({"label": label, "seq": seq}), "local"
        self.db.execute(
            """UPDATE llm_commentary_pool SET last_used_seq=?
               WHERE match_id='demo' AND label=? AND line=?""",
            (seq, label, row["line"]),
        )
        return row["line"], "model"

    def commentary_pool_count(self, label):
        row = self.db.execute(
            """SELECT count(*) FROM llm_commentary_pool
               WHERE match_id='demo' AND label=?""",
            (label,),
        ).fetchone()
        return row[0]

    def save_commentary_pool_lines(self, label, lines):
        ts = now()
        with self.transaction():
            self.db.executemany(
                """INSERT OR IGNORE INTO llm_commentary_pool
                   (match_id,label,line,source,created_at,last_used_seq)
                   VALUES('demo',?,?, 'model',?,0)""",
                [(label, line, ts) for line in lines],
            )

    def commentary_pool_refresh_due(self):
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        row = self.db.execute(
            "SELECT last_attempt,last_refresh FROM llm_pool_refresh WHERE match_id='demo'"
        ).fetchone()
        if not row or row["last_attempt"] != day or row["last_refresh"] != day:
            return True
        return any(self.commentary_pool_count(label) < 12
                   for label in ("0","1","2","3","4","6","W","Wd","Nb"))

    def mark_commentary_pool_attempt(self):
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self.transaction():
            self.db.execute(
                """INSERT INTO llm_pool_refresh(match_id,last_attempt,last_refresh)
                   VALUES('demo',?,NULL)
                   ON CONFLICT(match_id) DO UPDATE SET last_attempt=?""",
                (day, day),
            )

    def mark_commentary_pool_refresh(self):
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self.transaction():
            self.db.execute(
                """UPDATE llm_pool_refresh SET last_refresh=? WHERE match_id='demo'""",
                (day,),
            )
