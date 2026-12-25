"""Private conversation switcher, bookmarks, exports and reply preferences."""
from html import escape

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from database.repository import repo

router = Router(name="workspace")
STYLES = {
    "auto": ("Adaptive", "Match the length and style to the task."),
    "brief": ("Brief", "Give the answer first. Keep it to three short points when possible."),
    "tutor": ("Tutor", "Teach the idea with a worked example and one practice question."),
    "exam": ("Exam ready", "Write an exam answer with a definition, numbered points and relevant formulas."),
    "creative": ("Creative", "Use vivid, specific language and offer original alternatives when helpful."),
}
PAGE = 6


def button(label, action):
    return InlineKeyboardButton(text=label, callback_data="desk:" + action)


def markup(rows):
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def panel(uid, section, page=0):
    rows = []
    if section == "style":
        current = (await repo.chat_preferences(uid))["reply_style"]
        text = "<b>✦ Reply style</b>\n\nChoose how Aven answers in private chat. Your choice applies across chats.\n"
        for key, (name, description) in STYLES.items():
            text += f"\n<b>{name}</b> · {description}\n"
            rows.append([button(("✓  " if current == key else "") + name, "style:" + key)])
    else:
        if section == "chats":
            active = (await repo.chat_preferences(uid))["active_chat"]
            items = await repo.list_chats(uid, page * PAGE)
            text = ("<b>◫ My chats</b>\n\nSwitch topics without losing your place. "
                    "Use <code>/new Physics</code> to name a chat. General holds your original history.")
            rows.append([button("＋ New chat", "new"), button("↓ Export active", "export")])
            rows.append([button(("✓  " if active is None else "") + "General", "open:0")])
            for item in items[:PAGE]:
                label = item["title"] or f"New chat #{item['id']}"
                rows.append([button(("✓  " if active == item["id"] else "") + label, f"open:{item['id']}")])
        else:
            items = await repo.saved_answers(uid, page * PAGE)
            text = "<b>★ Saved answers</b>\n\n" + (
                "Choose an answer to read it again." if items else
                "Tap ☆ Save under a reply to keep it here.")
            for item in items[:PAGE]:
                rows.append([button(item["title"], f"read:{item['message_id']}:{page}")])
        arrows = []
        if page:
            arrows.append(button("← Previous", f"{section}:{page-1}"))
        if len(items) > PAGE:
            arrows.append(button("Next →", f"{section}:{page+1}"))
        if arrows:
            rows.append(arrows)
    rows.append([InlineKeyboardButton(text="← Home", callback_data="nav:start")])
    return text, markup(rows)


async def export_chat(message, uid):
    active = (await repo.chat_preferences(uid))["active_chat"]
    entries = await repo.db.fetch(
        """SELECT role, content FROM messages WHERE user_id = ?
           AND COALESCE(conversation_id, 0) = ? ORDER BY id""", uid, active or 0)
    if not entries:
        await message.answer("This chat is empty. Send a message before exporting.")
        return
    body = "\n\n".join(f"## {'You' if row['role'] == 'user' else 'Aven'}\n\n{row['content']}" for row in entries)
    await message.answer_document(BufferedInputFile(body.encode(), filename=f"aven-chat-{active or 'general'}.md"))


@router.message(Command("chats", "saved", "style", "new", "export"))
async def workspace_command(message: Message, command: CommandObject, state: FSMContext):
    if message.chat.type != "private":
        await message.reply("Open a private chat with Aven to use this command.")
        return
    await state.clear()
    uid = message.from_user.id
    if command.command == "new":
        title = " ".join((command.args or "").split())[:52]
        await repo.create_chat(uid, title)
        await message.answer(f"<b>＋ {escape(title or 'New chat')}</b>\n\nSend your first message. Switch back with /chats.", parse_mode="HTML")
    elif command.command == "export":
        await export_chat(message, uid)
    else:
        text, kb = await panel(uid, command.command)
        await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("desk:"))
async def workspace_action(callback: CallbackQuery, state: FSMContext):
    msg = callback.message
    uid = callback.from_user.id
    if not isinstance(msg, Message) or msg.chat.type != "private" or msg.chat.id != uid:
        await callback.answer("Open your private chat with Aven.", show_alert=True)
        return
    _, action, *args = callback.data.split(":")
    if action == "save" and msg.text:
        await repo.save_answer(uid, msg.message_id, " ".join(msg.text.split())[:55], msg.html_text)
        await callback.answer("Saved to /saved ★")
        return
    if action == "export":
        await callback.answer()
        await export_chat(msg, uid)
        return
    await state.clear()
    if action in ("new", "open"):
        if action == "new":
            await repo.create_chat(uid, "")
            text = "<b>＋ New chat</b>\n\nSend your first message to give this chat a title."
        else:
            chat_id = int(args[0]) or None
            if not await repo.select_chat(uid, chat_id):
                await callback.answer("Chat not found.")
                return
            recent = await repo.get_recent_messages(uid, limit=2, chat_id=chat_id)
            preview = "\n\n".join(f"<b>{'You' if m.role == 'user' else 'Aven'}</b>\n{escape(m.content[:420])}" for m in recent)
            text = "<b>✓ Chat selected</b>\n\n" + (preview or "No messages yet.") + "\n\nSend a message to continue."
        kb = markup([[button("← My chats", "chats"), button("↓ Export active", "export")]])
    elif action in ("read", "remove"):
        mid, page = map(int, args)
        if action == "remove":
            await repo.unsave(uid, mid)
            text, kb = await panel(uid, "saved", page)
        else:
            text = await repo.saved_answer(uid, mid)
            if not text:
                await callback.answer("This answer is no longer saved.")
                return
            kb = markup([[button("← Saved", f"saved:{page}"), button("Unsave", f"remove:{mid}:{page}")]])
    elif action in ("style", "chats", "saved"):
        if action == "style" and args and args[0] in STYLES:
            if (await repo.chat_preferences(uid))["reply_style"] == args[0]:
                await callback.answer("Already selected")
                return
            await repo.set_style(uid, args[0])
        text, kb = await panel(uid, action, int(args[0]) if args and action != "style" else 0)
    else:
        await callback.answer()
        return
    await callback.answer()
    send = msg.answer if action == "new" else msg.edit_text
    await send(text, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)
