"""Request-local Telegram previews for chat completion streams."""
import json
import time
from contextlib import contextmanager
from contextvars import ContextVar

from aiogram.exceptions import TelegramAPIError

from config import settings
from utils.math_text import readable_math
from providers.base import AIProviderError

preview = ContextVar("aven_preview", default=None)


@contextmanager
def live_reply(status):
    last = time.monotonic()
    enabled = True

    async def update(text):
        nonlocal last, enabled
        if not enabled or len(text) < 32 or time.monotonic() - last < 1.6:
            return
        last = time.monotonic()
        try:
            snippet = readable_math(text[:1750])
            if "\\" in snippet or "$" in snippet:
                return
            await status.edit_text(snippet + " ▍", parse_mode=None, disable_web_page_preview=True)
        except TelegramAPIError:
            enabled = False

    token = preview.set(update if settings.STREAM_REPLIES else None)
    try:
        yield
    finally:
        preview.reset(token)


async def completion_data(response):
    if "text/event-stream" not in response.headers.get("Content-Type", ""):
        return await response.json()
    text, usage, finished = "", {}, False
    async for line in response.content:
        if not line.startswith(b"data:"):
            continue
        payload = line[5:].strip()
        if payload == b"[DONE]":
            finished = True
            break
        data = json.loads(payload)
        if "error" in data:
            raise AIProviderError("Stream interrupted")
        usage = data.get("usage") or data.get("x_groq", {}).get("usage") or usage
        for choice in data.get("choices", []):
            finished |= bool(choice.get("finish_reason"))
            piece = choice.get("delta", {}).get("content")
            if piece:
                text += piece
                if preview.get():
                    await preview.get()(text)
    if not finished or not text:
        raise AIProviderError("Incomplete stream")
    return {"choices": [{"message": {"content": text}}], "usage": usage}
