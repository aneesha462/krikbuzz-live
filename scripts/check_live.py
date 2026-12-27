"""Measure delivery to 50 real WebSocket clients, then disconnect one and resume it."""
import argparse
import asyncio
from contextlib import AsyncExitStack
from math import ceil
from pathlib import Path
import tempfile

from aiohttp import ClientSession, TCPConnector
from aiohttp.test_utils import TestServer

from krikbuzz.server import create_app
from krikbuzz.store import now


async def next_ball(socket):
    async with asyncio.timeout(7):
        while True:
            msg = await socket.receive_json()
            if msg["type"] == "ball":
                return msg, now()


async def run(url=None, clients=50, samples=5, peer=None):
    async with AsyncExitStack() as stack:
        if not url:
            folder = stack.enter_context(tempfile.TemporaryDirectory())
            app,_ = create_app(Path(folder)/"test.sqlite")
            server = await stack.enter_async_context(TestServer(app))
            url = str(server.make_url("/"))
        base = url.rstrip("/")
        origins = [base] if not peer else [base,peer.rstrip("/")]
        session = await stack.enter_async_context(ClientSession(connector=TCPConnector(limit=clients+8)))
        async with session.get(base+"/api/health") as response:
            assert await response.json() == {"status":"ok"}
        async with session.get(base+"/api/matches") as response:
            since = (await response.json())["matches"][0]["seq"]
        async def connect(n, cursor):
            origin = origins[n%len(origins)].replace("http","ws",1)
            ws = await session.ws_connect(f"{origin}/ws?matchId=demo&since={cursor}")
            stack.push_async_callback(ws.close)
            return ws

        sockets = await asyncio.gather(*(connect(n,since) for n in range(clients)))
        async def one_round():
            return await asyncio.gather(*(next_ball(ws) for ws in sockets))
        # Discard any deliveries generated during connection setup.
        barrier = now()
        while True:
            batch = await one_round()
            since += 1
            assert all(b["seq"] == since for b,t in batch), "Gaps during connection setup"
            if batch[0][0]["timestamp"] >= barrier:
                break
        times = []
        last = batch[0][0]["timestamp"]
        for _ in range(samples):
            batch = await one_round()
            since += 1
            assert all(b["seq"] == since for b,t in batch), f"Missing or reordered ball {since}"
            assert all(b["commentary"] for b,t in batch)
            stamp = batch[0][0]["timestamp"]
            assert 0 <= stamp-last <= 3000, f"Simulator interval {stamp-last} ms"
            last = stamp
            times.extend(t-b["timestamp"] for b,t in batch)

        times.sort()
        print(f"{clients} sockets × {samples} live balls = {len(times)} ordered deliveries. "
              f"p50={times[len(times)//2]} ms, p95={times[ceil(len(times)*.95)-1]} ms, "
              f"max={times[-1]} ms",flush=True)
        assert min(times)>=0, "Synchronize client/server clocks before measuring latency"
        assert max(times)<1000, "Exceeded one-second target"
        await sockets[0].close()
        for _ in range(2):
            await next_ball(sockets[1])
        resumed = await connect(0,since)
        replay = [(await next_ball(resumed))[0]["seq"] for _ in range(3)]
        assert replay==[since+1,since+2,since+3]
        async with session.get(f"{base}/api/matches/demo/balls?since={since}") as response:
            persisted = (await response.json())["balls"]
            assert [b["seq"] for b in persisted[:3]]==replay
        print(f"Replay OK: {replay[:2]} before live {replay[2]}. HTTP agrees.",flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("url",nargs="?",help="Origin of your own running deployment. Default: local temporary server")
    parser.add_argument("--peer",help="Optional second instance sharing the same DB and Redis")
    parser.add_argument("--clients",type=int,default=50,choices=range(2,51),metavar="2..50")
    parser.add_argument("--samples",type=int,default=5)
    options = parser.parse_args()
    asyncio.run(run(**vars(options)))
