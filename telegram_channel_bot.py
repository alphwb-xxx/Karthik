#!/usr/bin/env python3
"""
Telegram Channel Cloner / Forwarder
====================================
Copies ALL content (videos, photos, files, text, etc.) from a source channel
to a target channel WITHOUT showing the source channel name or sender name
(uses copyMessage, so there is NO "forwarded from" tag).

Requirements:
    pip install -r requirements.txt

Setup:
    1. Create a bot with @BotFather and get BOT_TOKEN.
    2. Add the bot as ADMINISTRATOR to BOTH the source and target channels.
       (Must have permission to post messages and read history.)
    3. Run: python telegram_channel_bot.py
    4. In your private chat with the bot:
       /test <source link>   — verify bot can read the source channel
       /setsource <link>     — set the source channel
       /settarget  <link>    — set the target channel
       /clone                — copy ALL existing content source → target
    New posts in the source channel are copied automatically after that.

Admin must be given to the bot in both channels.
"""

import asyncio
import logging
import os
import re
from typing import Optional

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# Silence noisy connection libraries
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("telegram").setLevel(logging.INFO)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
log = logging.getLogger("channel_cloner")

CHANNEL_LINK_RE = re.compile(r"https?://t\.me/([a-zA-Z0-9_]+)")
USERNAME_RE = re.compile(r"^@?([a-zA-Z0-9_]{5,})$")

# Bot credentials (provided by user)
BOT_TOKEN = "8327296832:AAGHnhM_Q6rcMugILtlDhOlttyJO_H_XmsI"
BOT_USERNAME = "@AIO_HACKER_BOT"

HELP_TEXT = (
    f"🤖 *Channel Cloner Bot — {BOT_USERNAME}*\n\n"
    "Commands:\n"
    "/test <channel link>   — verify bot can read this channel\n"
    "/setsource <link>      — set the source channel\n"
    "/settarget <link>      — set the target channel\n"
    "/clone                 — copy ALL existing content source → target\n"
    "/status                — show current source / target\n"
    "/help                  — show this help\n\n"
    "The bot must be an ADMIN in BOTH channels with permission to post and read history.\n"
    "Content is copied with `copyMessage`, so there is NO \"forwarded from\" tag — "
    "source channel name and sender name are hidden.\n"
    "New posts in the source channel are copied automatically after setup."
)


def normalize_channel(value: str) -> str:
    value = value.strip()
    m = CHANNEL_LINK_RE.search(value)
    if m:
        return "@" + m.group(1)
    m = USERNAME_RE.match(value)
    if m:
        return "@" + m.group(1)
    return value


async def is_bot_admin(bot, chat_id) -> bool:
    try:
        me = await bot.get_me()
        member = await bot.get_chat_member(chat_id, me.id)
        log.info("Bot %s status in %s: %s", me.id, chat_id, member.status)
        return member.status in ("administrator", "creator")
    except Exception as e:
        log.warning("admin check failed for %s: %s", chat_id, e)
        return False


async def resolve_chat(bot, value: str):
    """Resolve a link / username / id to a chat object. Returns chat or None."""
    try:
        chat = await bot.get_chat(value)
        log.info("Resolved %s -> chat id=%s type=%s title=%s", value, chat.id, chat.type, chat.title)
        return chat
    except Exception as e:
        log.warning("resolve failed %s: %s", value, e)
        return None


async def start_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(HELP_TEXT, parse_mode="Markdown")


async def set_source(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.effective_message.reply_text(
            "Usage: /setsource <channel link or @username>"
        )
        return
    chat = await resolve_chat(context.bot, normalize_channel(context.args[0]))
    if not chat:
        await update.effective_message.reply_text(
            "❌ Could not resolve that channel. Make sure the bot is a member/admin there."
        )
        return
    if not await is_bot_admin(context.bot, chat.id):
        await update.effective_message.reply_text(
            "❌ Bot is not an administrator in that channel."
        )
        return
    context.bot_data["source"] = chat.id
    context.bot_data["source_title"] = chat.title or chat.username or str(chat.id)
    await update.effective_message.reply_text(
        f"✅ Source set to: {context.bot_data['source_title']} (`{chat.id}`)",
        parse_mode="Markdown",
    )


async def set_target(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.effective_message.reply_text(
            "Usage: /settarget <channel link or @username>"
        )
        return
    chat = await resolve_chat(context.bot, normalize_channel(context.args[0]))
    if not chat:
        await update.effective_message.reply_text(
            "❌ Could not resolve that channel. Make sure the bot is a member/admin there."
        )
        return
    if not await is_bot_admin(context.bot, chat.id):
        await update.effective_message.reply_text(
            "❌ Bot is not an administrator in that channel."
        )
        return
    context.bot_data["target"] = chat.id
    context.bot_data["target_title"] = chat.title or chat.username or str(chat.id)
    await update.effective_message.reply_text(
        f"✅ Target set to: {context.bot_data['target_title']} (`{chat.id}`)",
        parse_mode="Markdown",
    )


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    src = context.bot_data.get("source")
    tgt = context.bot_data.get("target")
    text = (
        f"*Source:* {context.bot_data.get('source_title', 'Not set')} `{src or '-'}`\n"
        f"*Target:* {context.bot_data.get('target_title', 'Not set')} `{tgt or '-'}`"
    )
    await update.effective_message.reply_text(text, parse_mode="Markdown")


async def test_source(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Verify the bot can read a channel's history."""
    if not context.args:
        await update.effective_message.reply_text(
            "Usage: /test <channel link or @username>"
        )
        return
    chat = await resolve_chat(context.bot, normalize_channel(context.args[0]))
    if not chat:
        await update.effective_message.reply_text(
            "❌ Could not resolve that channel."
        )
        return
    admin = await is_bot_admin(context.bot, chat.id)
    if not admin:
        await update.effective_message.reply_text(
            f"❌ Bot is NOT an administrator in `{chat.id}`.\n"
            "Add the bot as admin in that channel first.",
            parse_mode="Markdown",
        )
        return
    # Try to fetch 1 message from history
    try:
        messages = await context.bot.get_chat_history(chat_id=chat.id, limit=1)
        if messages:
            await update.effective_message.reply_text(
                f"✅ Channel `{chat.id}` is readable.\n"
                f"Admin: yes | History: accessible | Recent messages: {len(messages)}\n"
                "You can use /setsource with this channel.",
                parse_mode="Markdown",
            )
        else:
            await update.effective_message.reply_text(
                f"⚠️ Channel `{chat.id}` is readable but has NO message history.\n"
                "It may be empty or the bot was added recently.\n"
                "New posts will still copy automatically.",
                parse_mode="Markdown",
            )
    except Exception as e:
        log.exception("history test failed for %s", chat.id)
        await update.effective_message.reply_text(
            f"❌ Cannot read history from `{chat.id}`:\n{e}",
            parse_mode="Markdown",
        )


async def clone_all(context: ContextTypes.DEFAULT_TYPE, admin_chat_id: int):
    source = context.bot_data.get("source")
    target = context.bot_data.get("target")
    if not source or not target:
        await context.bot.send_message(admin_chat_id, "❌ Set /setsource and /settarget first.")
        return
    if not await is_bot_admin(context.bot, source):
        await context.bot.send_message(admin_chat_id, f"❌ Bot is not admin in source `{source}`.")
        return
    if not await is_bot_admin(context.bot, target):
        await context.bot.send_message(admin_chat_id, f"❌ Bot is not admin in target `{target}`.")
        return

    progress = await context.bot.send_message(admin_chat_id, "🔄 Cloning started...")
    offset_id: Optional[int] = None
    copied = 0
    skipped = 0

    while True:
        try:
            messages = await context.bot.get_chat_history(
                chat_id=source, limit=100, offset_id=offset_id
            )
        except Exception as e:
            log.error("get_chat_history error: %s", e)
            await context.bot.send_message(admin_chat_id, f"❌ History fetch error: {e}")
            return
        if not messages:
            log.info("No more messages to clone. Stopping at offset_id=%s", offset_id)
            break
        for msg in messages:
            try:
                await context.bot.copy_message(
                    chat_id=target,
                    from_chat_id=source,
                    message_id=msg.message_id,
                )
                copied += 1
                log.debug("Copied message %s", msg.message_id)
            except Exception as e:
                log.warning("skip message %s: %s", msg.message_id, e)
                skipped += 1
        offset_id = messages[-1].message_id
        if copied % 25 == 0 or skipped > 0:
            try:
                await progress.edit_text(
                    f"🔄 Cloning... {copied} copied, {skipped} skipped"
                )
            except Exception:
                pass
        await asyncio.sleep(0.1)

    try:
        await progress.edit_text(
            f"✅ Clone complete. {copied} messages copied, {skipped} skipped."
        )
    except Exception:
        await context.bot.send_message(
            admin_chat_id, f"✅ Clone complete. {copied} copied, {skipped} skipped."
        )


async def clone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    asyncio.create_task(clone_all(context, update.effective_chat.id))
    await update.effective_message.reply_text(
        "🚀 Cloning started in the background. I will notify you when it is done."
    )


async def on_new_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.channel_post
    if not msg:
        return
    source = context.bot_data.get("source")
    target = context.bot_data.get("target")
    if not source or not target:
        return
    if msg.chat.id != source:
        return
    try:
        await context.bot.copy_message(
            chat_id=target,
            from_chat_id=source,
            message_id=msg.message_id,
        )
        log.info("Auto-copied new post %s from source", msg.message_id)
    except Exception as e:
        log.warning("auto-copy failed %s: %s", msg.message_id, e)


def main():
    token = os.environ.get("BOT_TOKEN") or BOT_TOKEN
    if not token:
        raise SystemExit("Set the BOT_TOKEN environment variable.")

    app = Application.builder().token(token).build()

    app.add_handler(CommandHandler(["start", "help"], start_help))
    app.add_handler(CommandHandler("setsource", set_source))
    app.add_handler(CommandHandler("settarget", set_target))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("test", test_source))
    app.add_handler(CommandHandler("clone", clone))
    app.add_handler(
        MessageHandler(filters.UpdateType.CHANNEL_POST, on_new_post)
    )

    # Remove any webhook so polling can receive updates
    async def _startup(application):
        await application.bot.delete_webhook(drop_pending_updates=True)
        me = await application.bot.get_me()
        print(f"\n{'='*50}")
        print(f"BOT IS RUNNING: @{me.username} (id={me.id})")
        print(f"Send /start to @{me.username} in Telegram to test")
        print(f"{'='*50}\n")
        log.info("Bot @%s is online and polling", me.username)

    app.post_init = _startup

    log.info("Starting bot polling...")
    app.run_polling(allowed_updates=["message", "channel_post"], drop_pending_updates=True)


if __name__ == "__main__":
    main()