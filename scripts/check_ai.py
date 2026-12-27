"""An explicit provider check. Uses synthetic match data and makes four model calls."""
import asyncio
import os

from aiohttp import ClientSession
from dotenv import load_dotenv

from krikbuzz.ai import Language
from krikbuzz.game import new_game, advance


async def check():
    load_dotenv()
    async with ClientSession() as session:
        ai = Language(session)
        if not ai.enabled:
            raise SystemExit("Set LLM_URL and LLM_MODEL in the environment or .env first.")
        state = new_game()
        ball = advance(state,1,"4")
        line = await ai.commentary(ball)
        if not line:
            raise SystemExit("No valid commentary. Check model availability, latency and format.")
        print("Generated line:",line)
        answer = await ai.answer("Who is the top scorer?", state, ball)
        if "4 runs" not in answer:
            raise SystemExit("Model did not identify the top scorer question.")
        print(answer)
        if await ai.blocked("That was a great shot!"):
            raise SystemExit("Positive sample was rejected by the provider.")
        print("Positive moderation sample passed.")
        recap = await ai.summary(state["cards"][0],[ball])
        if recap["source"]!="model":
            raise SystemExit("Model did not produce valid highlight indices.")
        print("Model highlights:",recap["highlights"])


if __name__ == "__main__":
    asyncio.run(check())
