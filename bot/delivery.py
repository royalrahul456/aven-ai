"""Send a single readable answer, keeping long source text intact."""
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Message, BufferedInputFile
from bot.keyboards.main import get_response_action_keyboard
from utils.math_text import readable_math
from utils.formatting import format_aven_response_card, escape_html


async def deliver_answer(message: Message, status: Message, body: str,
                         model: str, theme_id: str, *, retry=False) -> None:
    body = readable_math(body)
    if not body.strip():
        await status.edit_text("No text came back. Try rephrasing or choose another model with /models.")
        return

    card = format_aven_response_card(body, model, theme_id)
    # Count UTF-16 units conservatively, excluding markup.
    if len((body + model).encode("utf-16-le")) > 7900:
        await message.reply_document(
            BufferedInputFile(body.encode("utf-8"), filename="aven-answer.md"),
            caption="Full answer · Markdown", parse_mode=None
        )
        await status.edit_text(
            f"<b>{escape_html(model)} · Preview</b>\n\n{escape_html(body[:1050].rstrip())}…"
            "\n\n<i>Full answer attached below.</i>",
            parse_mode="HTML", disable_web_page_preview=True
        )
        return

    keyboard = get_response_action_keyboard(retry) if message.chat.type == "private" else None
    try:
        await status.edit_text(card, parse_mode="HTML", disable_web_page_preview=True,
                               reply_markup=keyboard)
    except TelegramBadRequest:
        await status.edit_text(body, parse_mode=None, disable_web_page_preview=True,
                               reply_markup=keyboard)
