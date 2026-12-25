"""Main navigation and menu keyboards."""
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from utils.themes import get_theme


def get_start_keyboard(theme_id: str = "aven") -> InlineKeyboardMarkup:
    def button(label, target, style=None):
        return InlineKeyboardButton(text=label, callback_data="nav:" + target, style=style)

    return InlineKeyboardMarkup(inline_keyboard=[
        [button(f"{get_theme(theme_id).header_prefix}  Ask Aven", "chat", "primary"), button("\u2211  Maths", "math", "primary")],
        [button("◇  Think", "think"), button("◎  Search web", "web")],
        [button("▧  Create image", "image"), button("〈/〉 Code", "code")],
        [InlineKeyboardButton(text=label, callback_data="desk:" + action)
         for label, action in [("\u25eb Chats", "chats"), ("\u2605 Saved", "saved"), ("Style", "style")]],
        [button("\u2726  Studio   \u00b7   Study, media & tools", "studio")],
        [button("Models", "models"), button("Settings", "settings"), button("Help", "help")],
    ])


def get_back_keyboard(target: str = "nav:start") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Back", callback_data=target)]
        ]
    )


def get_ping_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔄 Ping Again", callback_data="nav:ping"),
                InlineKeyboardButton(text="🔙 Back", callback_data="nav:start")
            ]
        ]
    )


def get_help_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🚀 Basic", callback_data="help_cat:basic"),
                InlineKeyboardButton(text="🧠 AI Tools", callback_data="help_cat:tools")
            ],
            [
                InlineKeyboardButton(text="💻 Code", callback_data="help_cat:code"),
                InlineKeyboardButton(text="⚙️ Settings", callback_data="help_cat:settings")
            ],
            [
                InlineKeyboardButton(text="🌐 Special", callback_data="help_cat:special"),
                InlineKeyboardButton(text="📋 Full List", callback_data="help_cat:all")
            ],
            [
                InlineKeyboardButton(text="🔙 Back", callback_data="nav:start")
            ]
        ]
    )


def get_response_action_keyboard(retry=False) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=label, callback_data=f"refine:{key}")
        for key, label in [("short", "Shorter"), ("simple", "Simplify"), ("more", "Go deeper")]
    ], [
        InlineKeyboardButton(text="PDF", callback_data="studio:pdf"),
        InlineKeyboardButton(text="Listen", callback_data="studio:listen"),
        *([InlineKeyboardButton(text="Retry", callback_data="studio:retry")] if retry else []),
    ], [
        InlineKeyboardButton(text="\u2606 Save", callback_data="desk:save"),
        InlineKeyboardButton(text="\uff0b New chat", callback_data="desk:new"),
    ]])
