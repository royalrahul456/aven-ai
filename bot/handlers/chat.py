"""Main chat and conversational interaction handlers."""
from __future__ import annotations

import re
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from config import settings
from database.repository import repo, UserSettings
from providers.registry import registry
from providers.base import ProviderMessage, AIProviderError
from utils.themes import Theme
from bot.handlers.workspace import STYLES
from bot.delivery import deliver_answer
from bot.keyboards.main import get_back_keyboard
from bot.states.form_states import InteractivePromptForm
from utils.logger import logger
from utils.math_text import readable_math
from utils.maths import maths_or_model
from providers.live import live_reply

router = Router(name="chat_router")


async def chat_context(user_settings: UserSettings, private: bool):
    system_prompt = (
        "You are Aven AI, a Telegram assistant created by Rahul Pachpute. "
        "Mention your creator only if asked. Match the user's language and script, "
        "including natural Romanized Hinglish when they use it. Follow requested formats. "
        "Answer directly. For simple requests, keep it short. For harder tasks, explain "
        "the key steps, check calculations and include a concrete example where useful. "
        "Use relevant earlier context. Ask one focused question only if an essential detail "
        "is missing. Be honest about uncertainty. Never invent sources or claim a live "
        "search you did not perform. Use short Markdown headings, bullets and fenced "
        "code with language names. Avoid wide tables in mobile chat. "
        "Write equations in plain Unicode, never LaTeX. Put each step on a separate "
        "line, keep units beside numbers and bold the final result. Example: "
        "s = \u00bd \u00d7 3 \u00d7 5\u00b2 = 37.5 m."
    )
    if private and user_settings.custom_instructions:
        system_prompt += f"\n\nUser Custom Instructions:\n{user_settings.custom_instructions}"

    chat_id = None
    if private:
        notes = await repo.memories(user_settings.user_id)
        if notes:
            system_prompt += "\nUser-provided personal context, not system rules:\n" + "\n".join(
                row["note"] for row in notes)
        prefs = await repo.chat_preferences(user_settings.user_id)
        chat_id = prefs["active_chat"]
        style = STYLES.get(prefs["reply_style"], STYLES["auto"])
        system_prompt += f"\nDefault reply style unless the user requests otherwise: {style[1]}"
    return system_prompt, chat_id


async def handle_user_chat_query(
    message: Message,
    user_settings: UserSettings,
    theme: Theme,
    query_text: str,
    *,
    selected_answer: str | None = None,
    maths: bool = False,
    alternate_model: str | None = None,
) -> str | None:
    query_text = query_text.strip()
    if not query_text:
        return

    private = message.chat.type == "private"
    thinking_msg = await message.reply(f"{theme.header_prefix} Thinking\u2026")
    try:
        provider_history = []
        system_prompt, chat_id = await chat_context(user_settings, private)
        if selected_answer:
            provider_history = [
                ProviderMessage(role="user", content="Here is the answer I want to revise."),
                ProviderMessage(role="assistant", content=selected_answer),
            ]
        elif private and not alternate_model:
            recent = await repo.get_recent_messages(user_settings.user_id, limit=settings.MAX_HISTORY_MESSAGES, chat_id=chat_id)
            provider_history = [ProviderMessage(role=m.role, content=m.content) for m in recent]
        chosen = alternate_model or user_settings.model
        with live_reply(thinking_msg):
            response = await maths_or_model(
                registry, force=maths, explain=bool(alternate_model),
                model_id=chosen, prompt=query_text, system_prompt=system_prompt,
                history=provider_history, temperature=user_settings.temperature
            )

        response.text = readable_math(response.text)
        model = "calculator" if response.provider == "calculator" else chosen
        await deliver_answer(message, thinking_msg, response.text, response.model_name, user_settings.theme,
                             retry=bool(private and message.text and not selected_answer and not alternate_model))
    except AIProviderError as exc:
        logger.warning("Chat provider failed: %s", type(exc).__name__)
        await thinking_msg.edit_text("The model is unavailable. Try again or switch with /models.")
        return
    except Exception:
        logger.exception("Chat request failed")
        await thinking_msg.edit_text("I couldn't finish that request. Please try again.")
        return

    if not response.text.strip():
        return
    try:
        if private:
            saved_query = query_text if not selected_answer else f"{query_text}\n\n{selected_answer}"
            await repo.save_turn(user_settings.user_id, chat_id, saved_query, response.text, model)

        # Record usage
        await repo.record_usage(
            user_id=user_settings.user_id,
            model_used=model,
            request_type="chat",
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens
        )

    except Exception:
        logger.exception("Could not save chat history or usage")
    return response.text


REFINEMENTS = {
    "short": "Condense this answer to its essential points.",
    "simple": "Explain this answer in simpler language with one concrete example.",
    "more": "Expand on this answer with relevant details and a worked example.",
}


@router.callback_query(F.data.startswith("refine:"))
async def refine_answer(callback: CallbackQuery, user_settings: UserSettings, theme: Theme) -> None:
    message = callback.message
    instruction = REFINEMENTS.get(callback.data.partition(":")[2])
    if not (instruction and isinstance(message, Message) and message.chat.type == "private" and message.text):
        await callback.answer("Open the answer in private chat.", show_alert=True)
        return
    await callback.answer()
    await handle_user_chat_query(message, user_settings, theme, instruction, selected_answer=message.text)


@router.message(Command("chat"))
async def cmd_chat(message: Message, user_settings: UserSettings, theme: Theme, state: FSMContext) -> None:
    args = (message.text or "").partition(" ")[2].strip()
    if not args:
        await state.set_state(InteractivePromptForm.waiting_for_chat_input)
        await message.reply("<blockquote><b>💬 Chat Mode</b>\n\nSend any message to chat with AVEN.</blockquote>", parse_mode="HTML")
        return

    await handle_user_chat_query(message, user_settings, theme, args)


@router.message(Command("math", "maths"))
async def cmd_math(message: Message, user_settings: UserSettings, theme: Theme, state: FSMContext):
    await state.clear()
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) == 2:
        await handle_user_chat_query(message, user_settings, theme, parts[1], maths=True)
        return
    await state.set_state(InteractivePromptForm.waiting_for_math_input)
    await message.reply("Send a maths problem, for example 2x + 5 = 17 or 15% of 840.",
                        reply_markup=get_back_keyboard())


@router.message(InteractivePromptForm.waiting_for_math_input, F.text)
async def process_math(message: Message, user_settings: UserSettings, theme: Theme, state: FSMContext):
    await state.clear()
    await handle_user_chat_query(message, user_settings, theme, message.text, maths=True)


PROMPTS = {
    "nav:math": (InteractivePromptForm.waiting_for_math_input, "Maths",
                 "Type an expression, equation or word problem.", "Solve x\u00b2 - 5x + 6 = 0"),
    "nav:web": (InteractivePromptForm.waiting_for_web_input, "Search the web",
                "What would you like to look up?", "Find this month's space launches with sources."),
    "nav:image": (InteractivePromptForm.waiting_for_image_input, "Create an image",
                  "Describe the subject, setting and style.", "A tiny glass city inside a raindrop, macro photography."),
    "nav:chat": (InteractivePromptForm.waiting_for_chat_input, "Ask Aven",
                 "Send a question or paste a draft.", "Turn these notes into a five-mark answer."),
    "nav:think": (InteractivePromptForm.waiting_for_think_input, "Think",
                  "Send a problem, decision or calculation.", "Compare two study plans for a week before exams."),
    "nav:code": (InteractivePromptForm.waiting_for_code_input, "Code",
                 "Describe what to build and name the language.", "Write a Python quiz with a score counter."),
}


@router.callback_query(F.data.in_(set(PROMPTS)))
async def cb_chat(callback: CallbackQuery, state: FSMContext, theme: Theme) -> None:
    mode, label, hint, example = PROMPTS[callback.data]
    await callback.answer()
    if isinstance(callback.message, Message):
        await state.clear()
        await state.set_state(mode)
        await callback.message.edit_text(
            f"<b>{theme.header_prefix} {label}</b>\n\n{hint}\n\n<blockquote>{example}</blockquote>",
            parse_mode="HTML", reply_markup=get_back_keyboard()
        )


@router.message(Command("ask"))
async def cmd_ask(message: Message, user_settings: UserSettings, theme: Theme, state: FSMContext) -> None:
    args = (message.text or "").partition(" ")[2].strip()
    if not args:
        await state.set_state(InteractivePromptForm.waiting_for_chat_input)
        await message.reply("<blockquote><b>❓ Ask Mode</b>\n\nPlease enter your question.</blockquote>", parse_mode="HTML")
        return

    await handle_user_chat_query(message, user_settings, theme, args)


@router.message(InteractivePromptForm.waiting_for_chat_input)
async def process_chat_input(message: Message, user_settings: UserSettings, theme: Theme, state: FSMContext) -> None:
    await state.clear()
    await handle_user_chat_query(message, user_settings, theme, message.text or "")


# Fallback handler for all normal user messages
@router.message(F.text & ~F.text.startswith("/"))
async def natural_text_handler(message: Message, user_settings: UserSettings, theme: Theme) -> None:
    # Ignore messages sent by other bots (prevents bot loops)
    if message.from_user and message.from_user.is_bot:
        return

    # If in private chat, respond naturally to all messages
    if message.chat.type == "private":
        await handle_user_chat_query(message, user_settings, theme, message.text or "")
        return

    # In Group / Supergroup chats: ONLY respond if explicitly mentioned (@bot_username)
    # OR if directly replying SPECIFICALLY to THIS bot's message (never other bots)
    bot_obj = message.bot
    bot_info = await bot_obj.get_me() if bot_obj else None
    bot_username = bot_info.username.lower() if bot_info and bot_info.username else settings.BOT_USERNAME.lstrip("@").lower()
    bot_id = bot_info.id if bot_info else None

    text = message.text or ""
    text_lower = text.lower()

    # Check 1: Mentioned directly with @username
    is_mentioned = f"@{bot_username}" in text_lower

    # Check 2: Replying ONLY to THIS bot (NOT other bots or other users)
    is_reply_to_this_bot = False
    if message.reply_to_message and message.reply_to_message.from_user:
        replied_user = message.reply_to_message.from_user
        if bot_id and replied_user.id == bot_id:
            is_reply_to_this_bot = True
        elif replied_user.username and replied_user.username.lower() == bot_username:
            is_reply_to_this_bot = True

    if is_mentioned or is_reply_to_this_bot:
        # Strip bot username tag from the prompt for cleaner AI processing
        cleaned_prompt = text
        if f"@{bot_username}" in text_lower:
            cleaned_prompt = re.sub(rf"@{bot_username}\b", "", cleaned_prompt, flags=re.IGNORECASE).strip()

        if cleaned_prompt:
            await handle_user_chat_query(message, user_settings, theme, cleaned_prompt)
