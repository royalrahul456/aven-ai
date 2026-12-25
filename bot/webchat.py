"""Shared Telegram Mini App and standalone desktop chat endpoints."""
import asyncio
import json
import secrets
import time
from collections import deque
from pathlib import Path
from types import SimpleNamespace

from aiohttp import web
from aiogram.utils.web_app import safe_parse_webapp_init_data

from bot.handlers.chat import chat_context
from bot.handlers.workspace import STYLES
from config import MODELS_METADATA, settings
from database.repository import repo
from providers.base import ProviderMessage
from providers.registry import registry
from utils.logger import logger
from utils.math_text import readable_math
from utils.maths import maths_or_model
from utils.study import diagram, graph, exam_pdf

ROOT = Path(__file__).resolve().parent.parent
TOOLS = {
    "chat": "",
    "math": "Solve the problem with a clear formula and substitution.",
    "code": "Help with programming. Give runnable code in fenced blocks.",
    "write": "Help write or edit the requested piece. Give the draft first.",
    "ideas": "Brainstorm varied, concrete ideas, each with a short explanation.",
    "quiz": "Write a short multiple choice quiz with a separate answer key and explanations.",
    "cards": "Create five revision flashcards with separate question and answer lines.",
    "exam": "Write clear revision notes with headings, formulas, examples and two practice questions.",
}


def telegram_identity(data):
    if not data or not settings.TELEGRAM_BOT_TOKEN:
        raise web.HTTPUnauthorized()
    try:
        launch = safe_parse_webapp_init_data(token=settings.TELEGRAM_BOT_TOKEN, init_data=data)
        if launch.user and -60 <= time.time() - launch.auth_date.timestamp() < 86400:
            return launch.user
    except (ValueError, TypeError, KeyError, OverflowError):
        pass
    raise web.HTTPUnauthorized()


async def page(request):
    return web.FileResponse(ROOT / "chat.html", headers={"Cache-Control":"no-store","Referrer-Policy":"no-referrer"})


def install_chat(app, desktop_token=None):
    recent = {}
    running = set()

    async def api(request):
        if desktop_token is not None:
            if not secrets.compare_digest(request.headers.get("X-Aven-Session","").encode(), desktop_token.encode()):
                raise web.HTTPUnauthorized()
            person = SimpleNamespace(id=1, first_name="Local user", username=None)
        else:
            person = telegram_identity(request.headers.get("X-Telegram-Data", ""))
        uid = person.id
        try:
            data = await request.json()
        except (ValueError, UnicodeError):
            raise web.HTTPBadRequest()
        if not isinstance(data,dict):
            raise web.HTTPBadRequest()
        op = data.get("action")
        user = await repo.get_or_create_user(uid, person.username, person.first_name)

        if op == "init":
            models = [{"id":mid,"name":MODELS_METADATA[mid].name} for mid in registry.get_available_models()]
            return web.json_response(dict(name=person.first_name, model=user.model, models=models,
                                           styles={k:v[0] for k,v in STYLES.items()},
                                           style=(await repo.chat_preferences(uid))["reply_style"]))
        if op == "chats":
            offset = data.get("offset",0)
            if type(offset) is not int or not 0 <= offset <= 100000:
                raise web.HTTPBadRequest()
            return web.json_response(await repo.list_chats(uid, offset))
        if op == "style":
            style = data.get("style")
            if not isinstance(style,str) or style not in STYLES:
                raise web.HTTPBadRequest()
            await repo.set_style(uid, style)
            return web.json_response({})
        chat = data.get("chat")
        if chat is not None:
            if type(chat) is not int or not 0 <= chat < 2**63:
                raise web.HTTPBadRequest()
            if chat and not await repo.db.fetchval("SELECT id FROM conversations WHERE user_id=? AND id=?", uid, chat):
                raise web.HTTPNotFound()
        if op == "history" and chat is not None:
            before = data.get("before",2**63-1)
            if type(before) is not int or not 0 < before < 2**63:
                raise web.HTTPBadRequest()
            rows = await repo.db.fetch(
                """SELECT id,role,content FROM messages WHERE user_id=? AND COALESCE(conversation_id,0)=?
                   AND id < ? ORDER BY id DESC LIMIT 40""", uid, chat, before)
            return web.json_response(list(reversed(rows)))
        if op not in ("send","pdf","graph","diagram"):
            raise web.HTTPBadRequest()
        query = data.get("text")
        if not isinstance(query,str) or not query.strip() or len(query) > (60000 if op=="pdf" else 8000):
            raise web.HTTPBadRequest()
        now = time.monotonic()
        if len(recent) > 500:
            for key in list(recent):
                if recent[key][-1] < now-60:
                    del recent[key]
        bucket = recent.setdefault(uid,deque())
        while bucket and bucket[0] < now-60:
            bucket.popleft()
        if uid in running or len(bucket) >= settings.RATE_LIMIT_PER_MINUTE:
            raise web.HTTPTooManyRequests()
        bucket.append(now)
        if op != "send":
            try:
                if op == "pdf":
                    return web.Response(body=exam_pdf("Aven notes", query), content_type="application/pdf")
                return web.Response(body=(diagram if op=="diagram" else graph)(query),content_type="image/png")
            except ValueError as exc:
                raise web.HTTPBadRequest(text=str(exc)) from None
        model = data.get("model",user.model)
        tool = data.get("tool","chat")
        if not isinstance(model,str) or model not in MODELS_METADATA or not isinstance(tool,str) or tool not in TOOLS:
            raise web.HTTPBadRequest()
        running.add(uid)
        try:
            system, _ = await chat_context(user, True)
            history = [] if chat is None else await repo.get_recent_messages(uid,chat_id=chat)
            result = await asyncio.wait_for(maths_or_model(
                registry, force=tool=="math", model_id=model, prompt=query.strip(),
                history=[ProviderMessage(role=m.role,content=m.content) for m in history],
                system_prompt=system + "\n" + TOOLS[tool], temperature=user.temperature),timeout=100)
            answer = readable_math(result.text).strip()
            if not answer:
                raise web.HTTPBadGateway()
            if chat is None:
                chat = await repo.create_chat(uid, " ".join(query.split())[:52])
            used = "calculator" if result.provider=="calculator" else model
            await repo.save_turn(uid,chat or None,query,answer,used)
            try:
                await repo.record_usage(uid,used,"app",result.prompt_tokens,result.completion_tokens)
            except Exception:
                logger.exception("App usage recording failed")
            return web.json_response(dict(chat=chat,answer=answer,model=result.model_name))
        except web.HTTPException:
            raise
        except Exception as exc:
            logger.warning("Chat request failed (%s)",type(exc).__name__)
            raise web.HTTPBadGateway() from None
        finally:
            running.discard(uid)

    async def asset(request):
        return web.FileResponse(ROOT / request.match_info["file"])

    app.router.add_get(r"/{file:aven\.(?:css|js)}",asset)
    app.router.add_get("/app",page)
    app.router.add_post("/app/api",api)
