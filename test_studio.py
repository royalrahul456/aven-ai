"""Independent tests for Studio. Never contact Telegram, Gemini or production storage."""
import base64
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pymupdf as pdf
from aiogram import Bot, Dispatcher
from aiogram.types import Update
from aiohttp.test_utils import TestClient, TestServer
from aiohttp import web

from bot.handlers import attachments, studio
from config import settings
from database.db import Database
from database.repository import Repository
from main import studio_page
from providers import media
from providers.live import completion_data, live_reply, preview
from utils.study import graph, diagram, exam_pdf
from utils.themes import THEMES


class StudioTests(unittest.IsolatedAsyncioTestCase):
    def test_files(self):
        data = exam_pdf("Physics <test>", "## Forces\nF = ma\n"*75 + "Last question")
        with pdf.open(stream=data, filetype="pdf") as doc:
            self.assertGreater(len(doc), 1)
            self.assertIn("Last question", doc[-1].get_text())
            self.assertIn("Physics <test>", doc[0].get_text())
        for data in (graph("y = x² - 4"), diagram("A -> B -> C")):
            self.assertTrue(data.startswith(b"\x89PNG"))
            self.assertEqual(pdf.Pixmap(data).width, 1440)
        for expression in ["x**5", "1/x", "2^999999", "import os"]:
            with self.assertRaises(ValueError):
                graph(expression)

    def test_inputs(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf,"w") as doc:
            doc.writestr("word/document.xml", '<w:p xmlns:w="urn:word"><w:t>test</w:t></w:p>')
        self.assertIn("test", media.document_part("notes.docx",buf.getvalue())["text"])
        self.assertIn("Hi", media.document_part("file.txt", b"Hi")["text"])
        self.assertEqual(media.document_part("notes.pdf", b"%PDF")["inlineData"]["mimeType"],"application/pdf")
        with self.assertRaises(media.MediaError):
            media.document_part("file.exe", b"x")
        row = dict(q="2+2?", a="4", options=["1","2","3","4"], correct=3)
        self.assertEqual(studio.questions(json.dumps([row]),True), [row])
        with self.assertRaises(ValueError):
            studio.questions(json.dumps([dict(row, correct=4)]),True)

    async def test_media(self):
        def part(mime, raw):
            return [{"inlineData":{"mimeType":mime, "data":base64.b64encode(raw).decode()}}]
        with patch.object(media,"generate",new_callable=AsyncMock) as generate:
            generate.return_value = part("image/png", b"edited")
            self.assertEqual(await media.edit_image({}, "blue"), b"edited")
            generate.return_value = part("audio/L16", b"\0"*4800)
            data,ext = await media.narrate("Hi")
            self.assertIn(data[:4],(b"RIFF",b"OggS"))
            generate.return_value = [{"text":"photo answer"}]
            self.assertEqual(await media.read_media({}, "question"),"photo answer")

    async def test_stream(self):
        async def lines():
            for chunk in ("First part of a long answer for preview", " and end"):
                yield b'data: ' + json.dumps({"choices":[{"delta":{"content":chunk}}]}).encode()
            yield b"data: [DONE]"
        status = AsyncMock()
        response = SimpleNamespace(content=lines(), headers={"Content-Type":"text/event-stream"})
        with patch.object(settings,"STREAM_REPLIES",True), live_reply(status):
            with patch("providers.live.time", SimpleNamespace(monotonic=lambda:float("inf"))):
                data = await completion_data(response)
        self.assertIn(" and end",data["choices"][0]["message"]["content"])
        self.assertTrue(status.edit_text.await_count)
        self.assertIsNone(preview.get())

    async def test_storage(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Database()
            db.is_postgres = False
            db.db_path = str(Path(folder)/"studio.db")
            await db.initialize()
            r = Repository(db)
            await r.get_or_create_user(1)
            self.assertEqual(await r.remember(1,"Short replies"),1)
            self.assertEqual(await r.memories(2),[])
            await r.forget(2,1)
            self.assertEqual((await r.memories(1))[0]["note"],"Short replies")
            await r.forget(1,1)
            self.assertEqual(await r.memories(1),[])
            await r.record_usage(1,"local","graph")
            self.assertEqual((await r.usage_summary())[0]["requests"],1)

    async def test_app_route(self):
        app = web.Application()
        app.router.add_get("/app", studio_page)
        async with TestClient(TestServer(app)) as client:
            response = await client.get("/app")
            self.assertEqual(response.status,200)
            self.assertIn("tg.sendData",await response.text())

    async def test_retry_selected_question(self):
        from aiogram.types import CallbackQuery
        bot = Bot("123:local")
        person = {"id":7,"first_name":"Test","is_bot":False}
        question = {"message_id":1,"date":1,"chat":{"id":7,"type":"private"},
                    "from":person,"text":"/ask Original question"}
        answer = dict(question,message_id=2,text="Original answer",reply_to_message=question)
        callback = CallbackQuery.model_validate(
            {"id":"1","from":person,"chat_instance":"test","message":answer,"data":"studio:use:aven_flash"},
            context={"bot":bot})
        with patch.object(bot.session,"make_request",new_callable=AsyncMock), \
                patch.object(attachments.registry,"get_available_models",return_value=["aven_flash"]), \
                patch.object(attachments,"handle_user_chat_query",new_callable=AsyncMock) as respond:
            await attachments.answer_action(callback,SimpleNamespace(user_id=7),THEMES["aven"])
            self.assertEqual(respond.call_args.args[-1],"Original question")
            self.assertEqual(respond.call_args.kwargs["alternate_model"],"aven_flash")
        await bot.session.close()

    async def test_updates(self):
        bot = Bot("123:local")
        dp = Dispatcher()
        # Router instances already belong to the main dispatcher in other tests.
        user = SimpleNamespace(user_id=7,theme="aven",model="aven_auto")
        source = {"id":7,"first_name":"Test","is_bot":False}
        async def dispatch(router, **fields):
            data = {"message_id":1,"date":1,"chat":{"id":7,"type":"private"},"from":source,**fields}
            update = Update.model_validate({"update_id":1,"message":data},context={"bot":bot})
            await router.propagate_event("message",update.message,bot=bot, user_settings=user, theme=THEMES["aven"],
                state=dp.fsm.get_context(bot=bot,chat_id=7,user_id=7))
        with patch.object(bot.session,"make_request",new_callable=AsyncMock) as api, \
                patch.object(studio,"repo",new_callable=AsyncMock) as r, \
                patch.object(settings,"ADMIN_IDS","123"):
            await dispatch(studio.router,text="/admin")
            self.assertIn("Admin access",api.call_args.args[1].text)
            r.usage_summary.assert_not_called()
            await dispatch(studio.router,web_app_data={"button_text":"Aven","data":'{"tool":"graph","topic":"x+3"}'})
            r.record_usage.assert_awaited_once_with(7,"local","graph")
            await dispatch(studio.router,web_app_data={"button_text":"Aven","data":'{"tool":"admin","topic":"x"}'})
            self.assertIn("Invalid request",api.call_args.args[1].text)
            with patch.object(studio.registry,"execute_query",new_callable=AsyncMock) as generate:
                generate.return_value = SimpleNamespace(text='[{"q":"A?","a":"A","options":["A","B","C","D"],"correct":0}]',
                                                        prompt_tokens=4,completion_tokens=8)
                await dispatch(studio.router,text="/quiz Algebra")
                self.assertEqual(api.call_args.args[1].correct_option_ids,[0])
            with patch.object(attachments,"repo",new_callable=AsyncMock), \
                    patch.object(bot,"download",new_callable=AsyncMock,return_value=io.BytesIO(b"photo")), \
                    patch.object(media,"read_media",new_callable=AsyncMock,return_value="answer") as read, \
                    patch.object(attachments,"deliver_answer",new_callable=AsyncMock) as deliver:
                await dispatch(attachments.router,photo=[dict(file_id="a",file_unique_id="b",width=100,height=100,file_size=300)])
                read.assert_awaited_once()
                self.assertEqual(deliver.call_args.args[2],"answer")
        await bot.session.close()
