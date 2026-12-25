"""Offline HTTP and storage checks for Aven's chat UI."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock
from types import SimpleNamespace

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from bot.webchat import install_chat
from database.db import Database
from database.repository import Repository


class AppTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = Database()
        db.is_postgres = False
        db.db_path = str(Path(folder.name)/"chat.db")
        await db.initialize()
        self.repo = Repository(db)
        for path in ("bot.webchat.repo", "bot.handlers.chat.repo"):
            p = patch(path, self.repo)
            p.start()
            self.addCleanup(p.stop)
        app = web.Application()
        install_chat(app,desktop_token="test")
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def post(self, action, **data):
        return await self.client.post("/app/api", json={"action":action,**data},
                                      headers={"X-Aven-Session":"test"})

    async def test_pages(self):
        for url, marker in [("/app","How can I help?"),("/aven.js","/app/api"),("/aven.css","#composer")]:
            response = await self.client.get(url)
            self.assertEqual(response.status,200)
            self.assertIn(marker,await response.text())
        self.assertEqual((await self.client.post("/app/api",json={"action":"init"})).status,401)
        profile = await (await self.post("init")).json()
        self.assertEqual(profile["name"],"Local user")

    async def test_maths_and_history(self):
        first = await (await self.post("send",text="2x + 5 = 17",tool="math")).json()
        self.assertIn("x = 6",first["answer"])
        chats = await (await self.post("chats")).json()
        self.assertEqual(chats[0]["id"],first["chat"])
        rows = await (await self.post("history",chat=first["chat"])).json()
        self.assertEqual([m["role"] for m in rows],["user","assistant"])
        await self.post("style",style="brief")
        result = SimpleNamespace(text="OK",provider="fake",model_name="fake",prompt_tokens=1,completion_tokens=1)
        with patch("bot.webchat.registry.execute_query",new_callable=AsyncMock,return_value=result) as query:
            sent = await self.post("send",text="Explain that",chat=first["chat"])
            self.assertEqual(sent.status,200)
            self.assertEqual(query.call_args.kwargs["history"][-1].content,first["answer"])
            self.assertIn("three short points",query.call_args.kwargs["system_prompt"])
        self.assertEqual((await self.post("graph",text="x²-4")).content_type,"image/png")
        self.assertEqual((await self.post("pdf",text=first["answer"])).content_type,"application/pdf")

    async def test_private_chats(self):
        await self.repo.get_or_create_user(9)
        other = await self.repo.create_chat(9,"Someone else's chat")
        for action in ("send","history"):
            self.assertEqual((await self.post(action,chat=other,text="2+2")).status,404)
        self.assertEqual((await self.post("chats")).status,200)
        self.assertEqual(await (await self.post("chats")).json(),[])
        self.assertEqual((await self.post("send",text=" ",chat=None)).status,400)

    async def test_telegram_access(self):
        app = web.Application()
        install_chat(app)
        async with TestClient(TestServer(app)) as client:
            response = await client.post("/app/api",headers={"X-Aven-Session":"test"},json={"action":"init"})
            self.assertEqual(response.status,401)
            with patch("bot.webchat.telegram_identity",return_value=SimpleNamespace(id=4,first_name="Lee",username=None)):
                response = await client.post("/app/api",json={"action":"init"})
                self.assertEqual((await response.json())["name"],"Lee")
