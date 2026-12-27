"""Run against an isolated local Redis instance. CI uses this to exercise the real transport."""
import asyncio
from contextlib import AsyncExitStack
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from aiohttp.test_utils import TestClient,TestServer

from krikbuzz.server import create_app
from scripts.check_live import run


async def check():
    os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL","redis://127.0.0.1:6379/0")
    os.environ["REDIS_CHANNEL"] = "test:"+uuid4().hex
    os.environ["LLM_URL"] = ""
    os.environ["VAPID_SUBJECT"] = ""
    async with AsyncExitStack() as stack:
        root = stack.enter_context(tempfile.TemporaryDirectory())
        nodes = []
        for _ in range(2):
            app,svc = create_app(Path(root)/"shared.sqlite")
            client = await stack.enter_async_context(TestClient(TestServer(app)))
            nodes.append((client,svc))
        one,primary = nodes[0]
        two,secondary = nodes[1]
        channel = primary.hub.channel
        async with asyncio.timeout(6):
            while dict(await primary.hub.redis.pubsub_numsub(channel)).get(channel.encode(),0) < 2:
                await asyncio.sleep(.05)
        seq = secondary.store.state()["seq"]
        async with two.session.ws_connect(two.make_url(f"/ws?matchId=demo&since={seq}")) as ws:
            primary.hub.notify(dict(type="chat",text="cross-node"))
            async with asyncio.timeout(2):
                while True:
                    msg = await ws.receive_json()
                    if msg["type"] == "chat":
                        assert msg["text"] == "cross-node"
                        break
        print("Redis relayed chat from one to two.")
        await run(str(one.make_url("/")),peer=str(two.make_url("/")),samples=3)


if __name__=="__main__":
    asyncio.run(check())
