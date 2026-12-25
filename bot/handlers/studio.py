"""Private study library, memory controls and Telegram Mini App bridge."""
import json
import os
from html import escape

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import (BufferedInputFile, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup,
                           InputPollOption, KeyboardButton, Message, ReplyKeyboardMarkup, WebAppInfo)

from config import settings
from database.repository import repo
from providers.registry import registry
from utils.logger import logger
from utils.study import diagram, graph, exam_pdf

router = Router(name="studio")

TOOLS = {
    "exam": ("Exam PDF", "Types of beams"),
    "quiz": ("Quiz", "Newton's laws"),
    "cards": ("Flashcards", "Photosynthesis"),
    "graph": ("Plot a graph", "x^2 - 4"),
    "diagram": ("Flow diagram", "Water -> Steam -> Rain"),
}
INTRO = (
    "<b>✦ Aven Studio</b>\n\n"
    "<b>Study</b>   /exam · /quiz · /cards\n"
    "<b>Visuals</b>   /graph · /diagram\n"
    "<b>Memory</b>   /remember · /memory · /forget\n"
    "<b>Audio</b>   /speak or tap Listen under a reply\n\n"
    "<blockquote>Send a photo, PDF, DOCX, text file or voice note here. "
    "Caption a photo with /edit and your instructions to change it. "
    "Uploads and speech requests go to Gemini. Voice notes also get a spoken answer.</blockquote>\n\n"
    "Use /app for chat or /studyapp for full-screen study tools."
)


def menu():
    buttons = [InlineKeyboardButton(text=label, callback_data="learn:" + name)
               for name, (label, _) in TOOLS.items()]
    buttons.append(InlineKeyboardButton(text="← Home", callback_data="nav:start"))
    return InlineKeyboardMarkup(inline_keyboard=[buttons[i:i+2] for i in range(0,len(buttons),2)])


@router.callback_query(F.data == "nav:studio")
async def open_studio(callback: CallbackQuery, state: FSMContext):
    if not isinstance(callback.message, Message) or callback.message.chat.type != "private":
        await callback.answer("Open Studio in private chat.", show_alert=True)
        return
    await state.clear()
    await callback.answer()
    await callback.message.edit_text(INTRO, parse_mode="HTML", reply_markup=menu())


@router.callback_query(F.data.startswith("learn:"))
async def pick_tool(callback: CallbackQuery, state: FSMContext):
    tool = callback.data.split(":")[-1]
    if tool not in TOOLS or not isinstance(callback.message, Message) or callback.message.chat.type != "private":
        await callback.answer()
        return
    await callback.answer()
    await state.clear()
    await state.set_state("studio:topic")
    await state.update_data(tool=tool)
    label, example = TOOLS[tool]
    await callback.message.edit_text(f"<b>{label}</b>\n\nSend your topic or expression.\n\n<code>{escape(example)}</code>",
                                   parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                                       InlineKeyboardButton(text="← Studio", callback_data="nav:studio")]]))


async def send_pdf(message, title, body):
    data = exam_pdf(title, body)
    await message.answer_document(BufferedInputFile(data, filename="aven-notes.pdf"))


def questions(text, quiz):
    rows = json.loads(text.strip().removeprefix("```json").removeprefix("```").removesuffix("```"))
    if not isinstance(rows, list) or not 1 <= len(rows) <= 5:
        raise ValueError("Invalid study set")
    for row in rows:
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and 0 < len(row[k]) <= limit
                                               for k,limit in (("q",240),("a",160))):
            raise ValueError("Invalid card")
        if quiz:
            opts = row.get("options")
            if not (isinstance(opts,list) and len(opts)==4 and
                    all(isinstance(s,str) and 0 < len(s) <= 80 for s in opts)
                    and len(set(opts)) == 4 and type(row.get("correct")) is int and 0 <= row["correct"] < 4):
                raise ValueError("Invalid quiz")
    return rows


async def study(message, user, tool, topic):
    topic = topic.strip()
    if not topic or len(topic) > 3000:
        await message.answer(f"Send up to 3,000 characters. Try /{tool} {TOOLS[tool][1]}")
        return
    if tool in ("graph", "diagram"):
        try:
            data = (graph if tool == "graph" else diagram)(topic)
        except ValueError as exc:
            await message.answer(str(exc), parse_mode=None)
            return
        await message.answer_photo(BufferedInputFile(data, filename=tool+".png"))
        await repo.record_usage(user.user_id, "local", tool)
        return
    prompts = {
        "exam": "Write exam-ready notes in the user's language. Use ## headings, definitions, key points, formulas, a worked example and two revision questions with answers. Plain Unicode maths, no tables or LaTeX.",
        "cards": 'Return only a JSON array of five flashcards. Each object has q (question under 160 characters) and a (answer under 140 characters).',
        "quiz": 'Return only a JSON array of three accurate quiz objects. Keys are q (question under 180 chars), options (4 distinct strings under 60 chars each), correct (zero-based integer index), a (brief explanation under 140 chars).',
    }
    status = await message.answer("Preparing " + TOOLS[tool][0].lower() + "…")
    try:
        response = await registry.execute_query(model_id=user.model, prompt=topic,
                                                 system_prompt=prompts[tool], temperature=0.25)
        if tool == "exam":
            await send_pdf(message, topic, response.text)
            await status.edit_text("Exam notes ready.")
        else:
            rows = questions(response.text, tool == "quiz")
            if tool == "cards":
                body = "\n\n".join(f"<b>{i}. {escape(row['q'])}</b>\n<tg-spoiler>{escape(row['a'])}</tg-spoiler>"
                                   for i,row in enumerate(rows,1))
                await status.edit_text("✦ <b>Flashcards</b> · Tap to reveal\n\n" + body, parse_mode="HTML")
            else:
                await status.edit_text(f"✦ Quiz · {len(rows)} questions")
                for row in rows:
                    await message.answer_poll(question=row["q"], type="quiz",
                        options=[InputPollOption(text=s) for s in row["options"]],
                        correct_option_ids=[row["correct"]], explanation=row["a"], is_anonymous=True)
    except Exception as exc:
        logger.warning("Study tool failed: %s", type(exc).__name__)
        await status.edit_text("I couldn't prepare that study set. Try a narrower topic or switch /models.")
        return
    await repo.record_usage(user.user_id, user.model, tool, response.prompt_tokens, response.completion_tokens)


@router.message(Command("studio", "app", "studyapp", "admin", "memory", "remember", "forget", *TOOLS))
async def command_handler(message: Message, command: CommandObject, state: FSMContext, user_settings):
    if message.chat.type != "private":
        await message.reply("Open Aven in private chat for this feature.")
        return
    await state.clear()
    uid = message.from_user.id
    action, arg = command.command, (command.args or "").strip()
    if action == "studyapp":
        url = settings.MINI_APP_URL or (os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/") + "/app")
        if url.startswith("https://"):
            await message.answer("Open study tools", reply_markup=ReplyKeyboardMarkup(
                keyboard=[[KeyboardButton(text="Aven Studio", web_app=WebAppInfo(url=url.rstrip("/") + "/study"))]],
                resize_keyboard=True, one_time_keyboard=True))
        else:
            await message.answer(INTRO, parse_mode="HTML", reply_markup=menu())
    elif action in TOOLS:
        source = message.reply_to_message
        await study(message, user_settings, action, arg or (source.text if source and source.text else ""))
    elif action == "studio":
        await message.answer(INTRO, parse_mode="HTML", reply_markup=menu())
    elif action == "app":
        url = settings.MINI_APP_URL or (os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/") + "/app")
        if not url.startswith("https://"):
            await message.answer("The Mini App needs an HTTPS address. All five tools are available in /studio.")
            return
        await message.answer("Open Aven to chat and revisit conversations.", reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="Open Aven AI", web_app=WebAppInfo(url=url))]]))
        return
    elif action == "admin":
        if str(uid) not in settings.ADMIN_IDS.replace(" ", "").split(","):
            await message.answer("Admin access required.")
            return
        stats = await repo.get_system_stats(uid)
        rows = await repo.usage_summary()
        summary = [f"<b>{stats['total_users']} users · {stats['total_messages']} chat messages</b>",
                   "\nRequests · Users · Reported tokens"]
        summary.extend(f"{escape(r['request_type'])}   {r['requests']} · {r['people']} · {r['tokens']}" for r in rows)
        await message.answer("\n".join(summary), parse_mode="HTML")
    elif action == "remember":
        if not 1 <= len(arg) <= 250:
            await message.answer("Use /remember followed by a preference up to 250 characters. Notes are shared with your chat model across private conversations. Avoid secrets.")
            return
        slot = await repo.remember(uid, arg)
        await message.answer(f"Saved for private chats. Remove with /forget {slot}." if slot else "All 10 slots are full. Check /memory.")
    elif action == "forget":
        if arg not in {str(i) for i in range(1,11)}:
            await message.answer("Use /memory to find a number, then send /forget 1.")
            return
        await repo.forget(uid, int(arg))
        await message.answer(f"Memory slot {arg} is empty. Existing chat messages are unchanged.")
    else:
        rows = await repo.memories(uid)
        text = "\n".join(f"{r['slot']}. {r['note']}" for r in rows)
        await message.answer((text or "No saved preferences.") + "\n\n/remember I prefer short examples\n/forget 1\nNotes go to your chat model across private chats.", parse_mode=None)


@router.message(F.web_app_data, F.chat.type == "private")
async def app_data(message: Message, user_settings, state: FSMContext):
    try:
        payload = json.loads(message.web_app_data.data)
        tool, topic = payload["tool"], payload["topic"]
        if tool not in TOOLS or not isinstance(topic, str):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        await message.answer("Invalid request. Reopen /app.")
        return
    await state.clear()
    await study(message, user_settings, tool, topic)


@router.message(F.text, F.chat.type == "private", ~F.text.startswith("/"), StateFilter("studio:topic"))
async def topic_input(message: Message, user_settings, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    await study(message, user_settings, data["tool"], message.text)
