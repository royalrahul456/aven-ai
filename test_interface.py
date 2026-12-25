"""Offline Telegram navigation and answer rendering checks."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiogram import Bot, Dispatcher
from aiogram.types import Update

from bot.delivery import deliver_answer
from bot.handlers import get_main_router
from bot.handlers.chat import PROMPTS
from bot.handlers.settings import theme_preview
from bot.handlers.start import build_start_text
from bot.keyboards.main import get_start_keyboard
from database.repository import UserSettings
from utils.formatting import markdown_to_telegram_html
from utils.themes import THEMES


class InterfaceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.user = UserSettings(7, "aven_auto", 0.7, "aven", "", True, "")

    def test_theme_previews(self):
        for theme in THEMES.values():
            self.assertIn(theme.name, theme_preview(theme))
            self.assertIn("A &amp; B", build_start_text(self.user, theme, "A & B"))

    def test_code_and_links(self):
        source = '```python\nx = a < b\n\n\nprint("**")\n```'
        result = markdown_to_telegram_html(source)
        self.assertIn('x = a &lt; b\n\n\nprint("**")', result)
        self.assertIn('&quot;', markdown_to_telegram_html('[site](https://test.com/")'))
        self.assertEqual(markdown_to_telegram_html('a_b_c'), 'a_b_c')

    async def test_delivery(self):
        msg, status = AsyncMock(), AsyncMock()
        msg.chat.type = "private"
        await deliver_answer(msg, status, "Hello", "Aven", "aven")
        buttons = status.edit_text.call_args.kwargs["reply_markup"].inline_keyboard[0]
        self.assertEqual(len(buttons), 3)
        msg.chat.type = "group"
        await deliver_answer(msg, status, "Hello", "Aven", "aven")
        self.assertIsNone(status.edit_text.call_args.kwargs["reply_markup"])
        body = "🌙" * 4000
        await deliver_answer(msg, status, body, "Aven", "aven")
        self.assertEqual(msg.reply_document.call_args.args[0].data.decode(), body)

    async def test_navigation_and_refinement(self):
        bot = Bot("123:local_test")
        dp = Dispatcher()
        dp.include_router(get_main_router())
        state = dp.fsm.get_context(bot=bot, chat_id=7, user_id=7)
        user = {"id": 7, "is_bot": False, "first_name": "Lee"}
        message = {"message_id": 42, "date": 1, "chat": {"id": 7, "type": "private"},
                   "text": "The selected answer"}

        async def tap(data):
            query = {"id": "1", "chat_instance": "test", "from": user,
                     "message": message, "data": data}
            update = Update.model_validate({"update_id": 1, "callback_query": query})
            await dp.feed_update(bot, update, user_settings=self.user, theme=THEMES["aven"])

        with patch("bot.handlers.workspace.repo", new_callable=AsyncMock) as repo, patch.object(bot.session, "make_request", new_callable=AsyncMock) as request:
            repo.chat_preferences.return_value = {"active_chat": None, "reply_style": "auto"}
            repo.list_chats.return_value = []
            repo.saved_answers.return_value = []
            for row in get_start_keyboard().inline_keyboard:
                for button in row:
                    key = button.callback_data
                    request.reset_mock()
                    await tap(key)
                    self.assertGreaterEqual(request.await_count, 2, key)
                    if key in PROMPTS:
                        self.assertEqual(await state.get_state(), PROMPTS[key][0].state)
                    await tap("nav:start")
                    self.assertIsNone(await state.get_state())
            await tap("desk:save")
            repo.save_answer.assert_awaited_once_with(7, 42, message["text"], message["text"])
            await tap("desk:style:tutor")
            repo.set_style.assert_awaited_once_with(7, "tutor")
            with patch("bot.handlers.chat.handle_user_chat_query", new_callable=AsyncMock) as chat:
                await tap("refine:simple")
                self.assertEqual(chat.call_args.kwargs["selected_answer"], message["text"])
        await bot.session.close()
