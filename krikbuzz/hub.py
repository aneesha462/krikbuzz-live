"""One ordered writer per socket. Redis is a wake-up signal, never the replay log."""
import asyncio
import contextlib
import json
import logging
import os
import uuid

from aiohttp import web

from .store import encode

LOG = logging.getLogger(__name__)


class Hub:
    def __init__(self, store):
        self.store = store
        self.seen = store.state()["seq"]
        self.clients = {}
        self.tasks = set()
        self.node = uuid.uuid4().hex
        self.redis = None
        self.channel = os.getenv("REDIS_CHANNEL","krikbuzz:demo")

    def spawn(self, coroutine):
        task = asyncio.create_task(coroutine)
        self.tasks.add(task)
        task.add_done_callback(self.done)

    def done(self, task):
        self.tasks.discard(task)
        if not task.cancelled() and task.exception():
            LOG.error("Background task failed: %s", type(task.exception()).__name__)

    def fanout(self, event):
        line = encode(event)
        for ws, queue in list(self.clients.items()):
            try:
                queue.put_nowait(line)
            except asyncio.QueueFull:
                # Force slow clients through the same gap-free reconnect path.
                self.clients.pop(ws, None)
                self.spawn(ws.close(code=1013, message=b"Replay required"))

    def catch_up(self):
        state = self.store.snapshot()
        while self.seen < state["seq"]:
            for ball in self.store.balls(self.seen, state["seq"]):
                if ball["seq"] == state["seq"]:
                    ball["match"] = state
                self.fanout(ball)
                self.seen = ball["seq"]
                if ball["overEnd"]:
                    self.fanout(dict(type="leaderboard",leaderboard=self.store.board()))

    async def socket(self, request, since):
        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=4096)
        await ws.prepare(request)
        # No await between draining the local cursor, snapshotting and registering.
        # If another process commits now, this hub delivers it on its next catch_up.
        self.catch_up()
        high = self.seen
        if since > high:
            await ws.close(code=1008, message=b"Cursor ahead of match")
            return ws
        queue = self.clients[ws] = asyncio.Queue(maxsize=256)

        async def send(cursor):
            while cursor < high:
                for ball in self.store.balls(cursor,high,128):
                    await ws.send_str(encode(ball))
                    cursor = ball["seq"]
                await asyncio.sleep(0)
            if request.query.get("view") == "1":
                await ws.send_json(dict(type="ready",seq=high))
            while True:
                await ws.send_str(await queue.get())

        writer = asyncio.create_task(send(since))
        writer.add_done_callback(lambda _: self.spawn(ws.close()) if not ws.closed else None)
        try:
            async for _ in ws:
                pass  # read-only event stream; writes require authenticated HTTP
        finally:
            self.clients.pop(ws, None)
            writer.cancel()
            with contextlib.suppress(asyncio.CancelledError, ConnectionError):
                await writer
        return ws

    def notify(self, event=None):
        if event is None:
            self.catch_up()
        else:
            self.fanout(event)
        if self.redis:
            self.spawn(self.redis.publish(self.channel,encode(dict(node=self.node,event=event))))

    async def relay(self):
        while True:
            try:
                async with self.redis.pubsub() as sub:
                    await sub.subscribe(self.channel)
                    self.catch_up()
                    async for msg in sub.listen():
                        if msg["type"] == "message":
                            data = json.loads(msg["data"])
                            if data["node"] != self.node:
                                self.catch_up()
                                if data["event"]:
                                    self.fanout(data["event"])
            except Exception as exc:
                LOG.warning("Redis disconnected (%s), retrying", type(exc).__name__)
                await asyncio.sleep(1)

    async def reconcile(self):
        while True:
            await asyncio.sleep(.35)
            self.catch_up()

    async def start(self):
        url = os.getenv("REDIS_URL")
        if url:
            import redis.asyncio as redis
            self.redis = redis.from_url(url, socket_connect_timeout=2)
            self.spawn(self.relay())
            self.spawn(self.reconcile())

    async def stop(self):
        await asyncio.gather(*(ws.close(code=1001) for ws in list(self.clients)),return_exceptions=True)
        for task in list(self.tasks):
            task.cancel()
        await asyncio.gather(*list(self.tasks),return_exceptions=True)
        if self.redis:
            await self.redis.aclose()
