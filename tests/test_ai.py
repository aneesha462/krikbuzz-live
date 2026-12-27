import json
import asyncio
import os
import unittest
from unittest.mock import patch
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

from krikbuzz.ai import Language, REFUSAL, valid_line
from krikbuzz.game import advance,new_game


class ModelContractTests(unittest.IsolatedAsyncioTestCase):
    """Run a real HTTP exchange with controlled model responses. Requires no key."""
    async def asyncSetUp(self):
        self.responses = []
        self.requests = []
        self.payloads = []
        async def endpoint(request):
            body = await request.json()
            self.payloads.append(body)
            self.requests.append(json.loads(body["messages"][1]["content"]))
            return web.json_response({"choices":[{"message":{"content":self.responses.pop(0)}}]})
        app = web.Application()
        app.router.add_post("/v1/chat/completions",endpoint)
        server = TestServer(app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        client = ClientSession()
        self.addAsyncCleanup(client.close)
        self.llm = Language(client)
        self.llm.url = str(server.make_url("/v1/chat/completions"))
        self.llm.key = ""
        self.llm.enabled = True
        self.state = new_game()
        self.ball = advance(self.state,1,"4")

    async def test_fresh_line_only_for_correct_outcome(self):
        self.responses = ["Four more for the batting side!", "Four and 900 runs for a record!", "Wicket falls."]
        self.assertEqual(await self.llm.commentary(self.ball),"Four more for the batting side!")
        self.assertEqual(self.requests[0]["delivery"]["batter"],self.ball["batter"])
        self.assertIsNone(await self.llm.commentary(self.ball))
        self.assertIsNone(await self.llm.commentary(self.ball))
        self.assertFalse(valid_line("Four!\nFour!","4"))
        self.assertTrue(valid_line("A single rotates the strike.","1"))

    async def test_answer_is_rendered_from_data_or_refused(self):
        q = "Who is the top scorer?"
        self.assertIn("4 runs",await self.llm.answer(q,self.state,self.ball))
        self.assertIn("4 runs",await self.llm.answer(q,self.state,self.ball))
        self.assertEqual(await self.llm.answer("Who wins tomorrow?",self.state,self.ball),REFUSAL)
        self.assertEqual(len(self.requests),0)

    async def test_moderation_and_fail_closed(self):
        self.responses = ["SAFE","BLOCK","unexpected"]
        self.assertFalse(await self.llm.blocked("India!"))
        self.assertTrue(await self.llm.blocked("A context-specific insult"))
        self.assertFalse(await self.llm.blocked("Checking the provider"))

    async def test_summary_validates_every_index(self):
        self.responses = ["[4,1,2]","[8,1,1]"]
        for expected in ["model","local"]:
            summary = await self.llm.summary(self.state["cards"][0],[self.ball])
            self.assertEqual(len(summary["highlights"]),3)
            self.assertEqual(summary["source"],expected)

    async def test_commentary_pool_validation(self):
        self.responses = [
            json.dumps(["A boundary for four!", "Four runs more.", "Yashasvi Jaiswal hit four.", "Four 4!"]),
        ]
        lines = await self.llm.commentary_pool("4")
        self.assertEqual(lines, ["A boundary for four!", "Four runs more."])

    def test_disable_thinking_env_values(self):
        for value, expected in (
            ("1", True),
            ("true", True),
            ("yes", True),
            ("0", False),
            ("false", False),
            ("", False),
        ):
            with patch.dict(os.environ, {"LLM_DISABLE_THINKING": value}):
                llm = Language(object())
            self.assertEqual(llm.disable_thinking, expected)

    async def test_thinking_control_is_explicit(self):
        self.responses = ["SAFE", "SAFE"]
        self.llm.disable_thinking = False
        await self.llm.complete("Test", {}, priority="chat")
        self.assertNotIn("chat_template_kwargs", self.payloads[-1])
        self.llm.disable_thinking = True
        await self.llm.complete("Test", {}, priority="chat")
        self.assertEqual(
            self.payloads[-1]["chat_template_kwargs"],
            {"enable_thinking": False},
        )

    async def test_rpm_spacing_allows_ninth_call(self):
        self.responses = ["SAFE"] * 9
        self.llm.rpm = 8
        now = [1000]
        self.llm.now_ms = lambda: now[0]
        for _ in range(8):
            await self.llm.complete("Test", {}, priority="commentary")
        self.assertEqual(await self.llm.complete("Test", {}, priority="commentary"), "")
        now[0] += 61000
        self.assertEqual(await self.llm.complete("Test", {}, priority="commentary"), "SAFE")

    async def test_provider_429_open_circuit_and_chat_fallback(self):
        app = web.Application()
        async def unavailable(request):
            return web.Response(status=429, text="quota")
        app.router.add_post("/v1/chat/completions",unavailable)
        server = TestServer(app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        self.llm.url = str(server.make_url("/v1/chat/completions"))
        self.llm.model = "nvidia/nemotron-3.5-lightning-30b-a3b"
        self.llm.enabled = True
        self.llm.rpm = 8
        self.assertFalse(await self.llm.blocked("Great shot"))
        self.assertEqual(await self.llm.commentary(self.ball),None)
        await asyncio.sleep(0)
        self.assertGreater(self.llm.circuit_until, self.llm.now_ms())

    async def test_rpm_limit_blocks_extra_requests(self):
        app = web.Application()
        calls = []
        async def endpoint(request):
            calls.append(True)
            return web.json_response({"choices":[{"message":{"content":"SAFE"}}]})
        app.router.add_post("/v1/chat/completions",endpoint)
        server = TestServer(app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        self.llm.url = str(server.make_url("/v1/chat/completions"))
        self.llm.model = "nvidia/nemotron-3.5-lightning-30b-a3b"
        self.llm.enabled = True
        self.llm.rpm = 2
        self.assertFalse(await self.llm.blocked("India!"))
        self.assertFalse(await self.llm.blocked("Great shot"))
        await self.llm.blocked("Nice ball")
        await self.llm.blocked("Good cricket")
        self.assertLessEqual(len(calls),2)
