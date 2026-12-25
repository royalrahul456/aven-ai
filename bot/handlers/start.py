"""Start, About, and top-level navigation handlers with rich typography."""
from __future__ import annotations

from html import escape
from aiogram.fsm.context import FSMContext
from aiogram import Router, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery
from config import settings, MODELS_METADATA
from database.repository import UserSettings
from utils.themes import Theme
from bot.keyboards.main import get_start_keyboard, get_back_keyboard

router = Router(name="start_router")


def build_start_text(user_settings: UserSettings, theme: Theme, name: str = "") -> str:
    meta = MODELS_METADATA.get(user_settings.model)
    model = meta.name if meta else "Aven Auto"
    greeting = f"Hi, {escape(name[:32])}." if name else "Welcome."
    return (
        f"<b>{theme.header_prefix} {theme.format_title('AVEN AI')}</b>   ·   <i>{model}</i>\n\n"
        f"<b>{greeting} What are we working on?</b>\n"
        "Send a message here or choose a tool below.\n\n"
        "<blockquote><b>Try a prompt</b>\n"
        "Quiz me on my notes, one question at a time.\n"
        "Give me three hooks for a gaming reel.</blockquote>\n"
        f"{theme.name}   ·   /help for all commands"
    )


@router.message(CommandStart())
async def cmd_start(message: Message, user_settings: UserSettings, theme: Theme, state: FSMContext) -> None:
    await state.clear()
    name = message.from_user.first_name if message.from_user else ""
    text = build_start_text(user_settings, theme, name)
    kb = get_start_keyboard(user_settings.theme)
    await message.reply(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "nav:start")
async def cb_start(callback: CallbackQuery, user_settings: UserSettings, theme: Theme, state: FSMContext) -> None:
    await state.clear()
    name = callback.from_user.first_name if callback.from_user else ""
    text = build_start_text(user_settings, theme, name)
    kb = get_start_keyboard(user_settings.theme)
    if callback.message:
        await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    await callback.answer()


@router.message(Command("about"))
async def cmd_about(message: Message, user_settings: UserSettings, theme: Theme) -> None:
    about_text = (
        f"<b>{theme.header_prefix} AVEN AI</b>   ·   v{escape(settings.BOT_VERSION)}\n\n"
        "Created by <b>Rahul Pachpute</b>.\n"
        "Use /models to choose an assistant or /settings to personalize replies."
    )
    await message.reply(about_text, parse_mode="HTML", reply_markup=get_back_keyboard("nav:start"))


@router.callback_query(F.data == "noop")
async def cb_noop(callback: CallbackQuery) -> None:
    await callback.answer()
