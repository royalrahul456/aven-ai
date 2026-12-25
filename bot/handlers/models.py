"""Model selector, info cards, and switcher handlers with typography enhancements."""
from __future__ import annotations

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery
from config import MODELS_METADATA, ModelMetadata
from database.repository import repo, UserSettings
from providers.registry import registry
from utils.themes import Theme
from utils.fonts import to_sans_bold, to_serif_bold, to_mono
from bot.keyboards.models import get_models_keyboard, get_model_detail_keyboard
from bot.keyboards.main import get_back_keyboard

router = Router(name="models_router")


def build_model_selector_text(current_model_id: str, theme: Theme) -> str:
    meta = MODELS_METADATA.get(current_model_id)
    name = meta.name if meta else "Aven Auto"
    return (
        f"<b>{theme.header_prefix} {theme.format_title('Models')}</b>   ·   {name}\n\n"
        "Choose <b>Aven Auto</b> for everyday tasks or pick a specialist.\n"
        "<i>Tap a model to see its strengths. A lock means it needs setup.</i>"
    )


def build_model_detail_text(model_id: str, is_active: bool, theme: Theme) -> str:
    meta = MODELS_METADATA.get(model_id)
    if not meta:
        return "Unknown model."
    status = "Configured" if registry.is_model_available(model_id) else "Needs setup"
    selected = "   ·   Selected" if is_active else ""
    return (
        f"<b>{meta.emoji} {theme.format_title(meta.name)}</b>   ·   {meta.badge}\n\n"
        f"{meta.description}\n\n<i>{meta.provider}   ·   {status}{selected}</i>"
    )


@router.message(Command("models"))
async def cmd_models(message: Message, user_settings: UserSettings, theme: Theme) -> None:
    text = build_model_selector_text(user_settings.model, theme)
    kb = get_models_keyboard(user_settings.model)
    await message.reply(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "nav:models")
async def cb_models(callback: CallbackQuery, user_settings: UserSettings, theme: Theme) -> None:
    text = build_model_selector_text(user_settings.model, theme)
    kb = get_models_keyboard(user_settings.model)
    if callback.message:
        await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("model_view:"))
async def cb_model_view(callback: CallbackQuery, user_settings: UserSettings, theme: Theme) -> None:
    model_id = callback.data.split(":")[1]
    is_active = (user_settings.model == model_id)
    text = build_model_detail_text(model_id, is_active, theme)
    kb = get_model_detail_keyboard(model_id, is_active)
    if callback.message:
        await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("model_select:"))
async def cb_model_select(callback: CallbackQuery, user_settings: UserSettings, theme: Theme) -> None:
    model_id = callback.data.split(":")[1]
    meta = MODELS_METADATA.get(model_id)
    if not meta:
        await callback.answer("Model not recognized.", show_alert=True)
        return

    is_available = registry.is_model_available(model_id)
    if not is_available:
        await callback.answer(
            f"⚠️ {meta.name} is currently unavailable because its API key is not configured.",
            show_alert=True
        )
        return

    await repo.update_user_model(user_settings.user_id, model_id)
    user_settings.model = model_id

    title = theme.format_title("MODEL ACTIVATED")
    confirm_text = (
        f"<blockquote><b>{theme.header_prefix} {title}</b>\n\n"
        f"Switched engine to <b>{meta.emoji} {meta.name}</b>.\n\n"
        f"<i>Future prompts will now route to this engine.</i></blockquote>"
    )

    if callback.message:
        await callback.message.edit_text(confirm_text, parse_mode="HTML", reply_markup=get_back_keyboard("nav:models"))
    await callback.answer(f"Switched to {meta.name}!")


@router.callback_query(F.data.startswith("model_info:"))
async def cb_model_info(callback: CallbackQuery, theme: Theme) -> None:
    model_id = callback.data.split(":")[1]
    meta = MODELS_METADATA.get(model_id)
    if not meta:
        await callback.answer("Unknown model", show_alert=True)
        return

    info_text = (
        f"<b>{theme.header_prefix} {meta.name}</b>\n\n"
        f"Provider    {meta.provider}\n"
        f"Specialty    {meta.badge}\n"
        f"Model ID    <code>{meta.id}</code>"
    )

    if callback.message:
        await callback.message.edit_text(info_text, parse_mode="HTML", reply_markup=get_back_keyboard(f"model_view:{model_id}"))
    await callback.answer()
