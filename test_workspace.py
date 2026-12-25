"""Offline tests for private chat storage and answer preferences."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bot.handlers.chat import handle_user_chat_query
from bot.handlers.workspace import export_chat, panel
from database.db import Database
from database.repository import Repository
from utils.themes import THEMES


class WorkspaceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Database()
        self.db.is_postgres = False
        self.db.db_path = str(Path(folder.name) / "test.db")
        await self.db.initialize()
        self.repo = Repository(self.db)
        self.user = await self.repo.get_or_create_user(7)
        await self.repo.get_or_create_user(8)

    async def test_threads(self):
        r = self.repo
        await r.add_message(7, "user", "Original")
        first = await r.create_chat(7, "")
        second = await r.create_chat(7, "Math")
        await r.save_turn(7, first, "Physics notes", "Force", "auto")
        self.assertEqual((await r.chat_preferences(7))["active_chat"], second)
        self.assertFalse(await r.select_chat(8, first))
        self.assertEqual(await r.get_recent_messages(8, chat_id=first), [])
        self.assertEqual(await r.get_recent_messages(7, chat_id=second), [])
        self.assertEqual((await r.get_recent_messages(7))[0].content, "Original")
        self.assertIn("Physics notes", [c["title"] for c in await r.list_chats(7, 0)])
        await r.select_chat(7, first)
        msg = AsyncMock()
        with patch("bot.handlers.workspace.repo", r):
            await export_chat(msg, 7)
        body = msg.answer_document.call_args.args[0].data.decode()
        self.assertIn("Force", body)
        self.assertNotIn("Original", body)

    async def test_bookmarks(self):
        r = self.repo
        for mid in range(8):
            await r.save_answer(7, mid, "title", "<b>saved</b>")
        await r.save_answer(7, 1, "duplicate", "changed")
        await self.db.initialize()
        self.assertEqual(await r.saved_answer(7, 1), "<b>saved</b>")
        self.assertIsNone(await r.saved_answer(8, 1))
        await r.unsave(8, 1)
        self.assertEqual(len(await r.saved_answers(7, 6)), 2)
        with patch("bot.handlers.workspace.repo", r):
            _, kb = await panel(7, "saved")
            self.assertEqual(kb.inline_keyboard[-2][0].callback_data, "desk:saved:1")
        await r.unsave(7, 1)
        self.assertIsNone(await r.saved_answer(7, 1))

    async def test_style_and_context(self):
        r = self.repo
        await r.remember(7, "private memory")
        await r.set_style(7, "tutor")
        active = await r.create_chat(7, "Lesson")
        await r.save_turn(7, active, "Question", "Answer", "auto")
        msg = AsyncMock()
        msg.chat.type = "private"
        response = SimpleNamespace(provider="mock", text="Result", model_name="Auto", prompt_tokens=1, completion_tokens=1)
        with patch("bot.handlers.chat.repo", r), patch("bot.handlers.chat.registry.execute_query", return_value=response) as query:
            await handle_user_chat_query(msg, self.user, THEMES["aven"], "Continue")
            self.assertIn("private memory", query.call_args.kwargs["system_prompt"])
            self.assertIn("practice question", query.call_args.kwargs["system_prompt"])
            self.assertEqual(query.call_args.kwargs["history"][-1].content, "Answer")
            self.assertEqual(len(await r.get_recent_messages(7, chat_id=active)), 4)
            msg.chat.type = "group"
            await handle_user_chat_query(msg, self.user, THEMES["aven"], "Group")
            self.assertEqual(query.call_args.kwargs["history"], [])
            self.assertNotIn("private memory", query.call_args.kwargs["system_prompt"])
            self.assertNotIn("practice question", query.call_args.kwargs["system_prompt"])
