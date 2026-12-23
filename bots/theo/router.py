from __future__ import annotations

import asyncio
import logging
from typing import Any

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllPrivateChats,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
    Message,
)

from core.telegram_runtime import build_router
from shared.services.container import ServiceContainer
from bots.theo.handlers.messages import handle_bible_detection
from bots.theo.services.devotional_service import VOTDService
from bots.theo.utils.bible_ref_parser import find_scripture_references
from bots.theo.utils.keyboards import (
    SavedVersesPage,
    VerseAction,
    build_theo_reply_keyboard,
    build_theo_welcome_inline_keyboard,
    build_verse_actions_keyboard,
    build_verse_compare_drawer,
)

logger = logging.getLogger(__name__)

VALID_TRANSLATIONS = {"kjv", "asv", "web", "bbe"}
THEO_PHOTO: str | None = None


TRANSLATION_DESCRIPTIONS = (
    "<b>Choose your preferred Bible translation:</b>\n"
    "<blockquote>"
    "<b>KJV</b> — King James Version\n"
    "<b>ASV</b> — American Standard Version\n"
    "<b>WEB</b> — World English Bible\n"
    "<b>BBE</b> — Bible in Basic English"
    "</blockquote>"
)


def build_translation_selection_keyboard(active_trans: str | None = None) -> InlineKeyboardMarkup:
    """Inline keyboard for selecting Bible translation preference."""
    active = (active_trans or "").lower()
    buttons = [
        InlineKeyboardButton(
            text=code.upper(),
            style="primary" if code == active else None,
            callback_data=f"theo_set_trans_{code}",
        )
        for code in ("kjv", "asv", "web", "bbe")
    ]
    return InlineKeyboardMarkup(inline_keyboard=[buttons])


def build_theo_router(description: str) -> Router:
    router = build_router(
        "theo",
        description,
        include_base_commands=False,
        include_admin_commands=False,
        include_tour=False,
    )

    @router.startup()
    async def on_startup(bot: Bot, services: ServiceContainer) -> None:
        import os
        from aiogram.types import (
            BotCommandScopeAllChatAdministrators,
            BotCommandScopeAllGroupChats,
            BotCommandScopeChat,
        )

        private_commands = [
            BotCommand(command="start", description="Meet Theo"),
            BotCommand(command="profile", description="View your Theo profile"),
            BotCommand(command="help", description="Show help information"),
            BotCommand(command="translation", description="Change personal translation"),
            BotCommand(command="subscribe", description="Subscribe to daily verses"),
            BotCommand(command="unsubscribe", description="Unsubscribe from daily verses"),
        ]

        try:
            await bot.set_my_commands(private_commands, scope=BotCommandScopeAllPrivateChats())
            await bot.delete_my_commands(scope=BotCommandScopeAllGroupChats())
            await bot.delete_my_commands(scope=BotCommandScopeAllChatAdministrators())

            admin_ids_str = os.getenv("ADMIN_OWNER_ID") or os.getenv("ADMIN_IDS") or ""
            admin_ids = [int(x.strip()) for x in admin_ids_str.split(",") if x.strip().isdigit()]
            for admin_id in admin_ids:
                try:
                    await bot.delete_my_commands(scope=BotCommandScopeChat(chat_id=admin_id))
                except Exception:
                    pass
        except Exception as e:
            logger.warning(f"Failed to set Theo commands: {e}")

        from bots.theo.services.scheduler import setup_theo_scheduler
        setup_theo_scheduler(bot, services)

    # -------------------------------------------------------------------------
    # COMMAND: /start
    # -------------------------------------------------------------------------
    @router.message(Command("start"))
    async def start(message: Message, services: ServiceContainer) -> None:
        if message.chat.type != "private":
            return

        user = await services.identity.resolve_telegram_user(message.from_user)
        first_name = message.from_user.first_name or "Friend"

        # Auto-subscribe user to Theo's Daily Verse of the Day on /start
        try:
            existing_sub = await services.users.get_subscription(user["id"], "theo", "daily_devotional")
            if not existing_sub:
                await services.users.set_subscription(user["id"], "theo", "daily_devotional", enabled=True)
        except Exception as e:
            logger.warning(f"Failed to auto-subscribe user {user['id']} on /start: {e}")

        if user.get("engagement_level") == "new":
            welcome_text = (
                f"Welcome, <b>{first_name}</b>! I'm Theo, your daily Bible companion.\n\n"
                f"I send you a fresh verse every morning at 6:00 AM, and you can send any passage (like <code>John 3:16</code>) anytime to read or save it."
            )
            await services.users.set_engagement_level(user["id"], "active")
        else:
            welcome_text = (
                f"Good to see you again, <b>{first_name}</b>.\n\n"
                f"Type any Bible reference to look it up, or tap an option below."
            )

        reply_menu = build_theo_reply_keyboard()
        inline_menu = build_theo_welcome_inline_keyboard()

        await message.answer(welcome_text, parse_mode="HTML", reply_markup=reply_menu)
        if THEO_PHOTO:
            await message.answer_photo(
                photo=THEO_PHOTO,
                caption="Quick shortcuts below.",
                parse_mode="HTML",
                reply_markup=inline_menu,
            )
        else:
            await message.answer(
                "Quick shortcuts below.",
                parse_mode="HTML",
                disable_web_page_preview=True,
                reply_markup=inline_menu,
            )

    # -------------------------------------------------------------------------
    # GLOBAL BUTTON 1: 👤 My Profile / /profile
    # -------------------------------------------------------------------------
    @router.message(F.text == "My Profile")
    @router.message(Command("profile"))
    async def profile_handler(message: Message, services: ServiceContainer) -> None:
        if message.chat.type != "private":
            return

        await send_theo_profile(message, services)

    @router.callback_query(F.data == "theo_profile")
    async def inline_profile_handler(callback: CallbackQuery, services: ServiceContainer) -> None:
        await callback.answer()
        await send_theo_profile(callback.message, services, telegram_user=callback.from_user)

    async def send_theo_profile(
        message: Message, services: ServiceContainer, telegram_user: Any | None = None
    ) -> None:
        user_from = telegram_user or message.from_user
        user = await services.identity.resolve_telegram_user(user_from)

        # Fetch daily devotional subscription status
        sub = await services.users.get_subscription(user["id"], "theo", "daily_devotional")
        subscribed_text = "Subscribed (6:00 AM)" if (sub and sub.get("enabled")) else "Not subscribed"

        # Fetch translation preference
        state = await services.users.get_user_state(user["id"], "theo")
        translation = state.get("translation", "kjv").upper()

        display_name = user.get("display_name") or user_from.first_name or "Friend"
        saved_verses = await services.users.get_saved_verses(user["id"], "theo")
        card_text = (
            f"<b>{display_name}'s Profile</b>\n\n"
            f"Translation: <b>{translation}</b>\n"
            f"Daily Verse: <b>{subscribed_text}</b>\n"
            f"Saved Verses: <b>{len(saved_verses)}</b>"
        )

        await message.answer(
            card_text,
            parse_mode="HTML",
            reply_markup=build_theo_reply_keyboard(),
        )

    # -------------------------------------------------------------------------
    # GLOBAL BUTTON 2: ℹ️ Help / /help
    # -------------------------------------------------------------------------
    @router.message(F.text == "Help")
    @router.message(Command("help"))
    async def help_handler(message: Message) -> None:
        if message.chat.type != "private":
            return
        await send_theo_help(message)

    @router.callback_query(F.data == "theo_help")
    async def inline_help_handler(callback: CallbackQuery) -> None:
        await callback.answer()
        await send_theo_help(callback.message)

    async def send_theo_help(message: Message) -> None:
        help_text = (
            "<b>How to use Theo</b>\n"
            "<blockquote>• <b>Look up a verse:</b> Send any reference (e.g. <code>Psalm 23:1-6</code>)\n"
            "• <b>Saved Verses:</b> View your bookmarked passages\n"
            "• <b>/translation:</b> Switch between KJV, ASV, WEB, and BBE\n"
            "• <b>/subscribe</b> or <b>/unsubscribe:</b> Manage your 6:00 AM daily verse</blockquote>"
        )
        await message.answer(
            help_text,
            parse_mode="HTML",
            disable_web_page_preview=True,
            reply_markup=build_theo_welcome_inline_keyboard(),
        )

    # -------------------------------------------------------------------------
    # BOT-SPECIFIC BUTTON: 🔍 Search Scripture
    # -------------------------------------------------------------------------
    @router.message(F.text == "Search Scripture")
    @router.callback_query(F.data == "theo_search_scripture")
    async def search_scripture_handler(event: Message | CallbackQuery) -> None:
        is_callback = isinstance(event, CallbackQuery)
        message = event.message if is_callback else event

        if is_callback:
            await event.answer()

        if message.chat.type != "private":
            return
        prompt_text = (
            "<b>🔍 Search Scripture</b>\n\n"
            "Type any Bible reference directly in this chat! Examples:\n"
            "• <code>John 3:16</code>\n"
            "• <code>Psalm 23:1-6</code>\n"
            "• <code>Romans 8:28</code>\n"
            "• <code>1 Cor 13:4-7</code>\n\n"
            "I will immediately fetch the verse for you in your preferred translation! 📖"
        )
        await message.answer(prompt_text, parse_mode="HTML", reply_markup=build_theo_reply_keyboard())

    # -------------------------------------------------------------------------
    # BOT-SPECIFIC BUTTON 3: 🔖 Saved Verses
    # -------------------------------------------------------------------------
    @router.message(F.text == "Saved Verses")
    async def saved_verses_handler(message: Message, services: ServiceContainer) -> None:
        if message.chat.type != "private":
            return
        await send_saved_verses_page(message, services, page=1)

    @router.callback_query(SavedVersesPage.filter())
    async def inline_saved_verses_page(
        callback: CallbackQuery, callback_data: SavedVersesPage, services: ServiceContainer
    ) -> None:
        await callback.answer()
        await send_saved_verses_page(callback, services, page=callback_data.page)

    async def send_saved_verses_page(
        message: Message | CallbackQuery,
        services: ServiceContainer,
        page: int = 1
    ) -> None:
        telegram_user = message.from_user
        user = await services.identity.resolve_telegram_user(telegram_user)

        user_state = await services.users.get_user_state(user["id"], "theo")
        translation = user_state.get("translation", "kjv") if user_state else "kjv"

        verses = await services.users.get_saved_verses(user["id"], "theo")

        is_callback = isinstance(message, CallbackQuery)
        reply_target = message.message if is_callback else message

        if not verses:
            msg = "You have no saved verses yet.\n\nTap <b>Save</b> on any verse to bookmark it here."
            if is_callback:
                await reply_target.edit_text(msg, parse_mode="HTML")
            else:
                await reply_target.answer(msg, parse_mode="HTML", reply_markup=build_theo_reply_keyboard())
            return

        PER_PAGE = 3
        total_pages = max(1, (len(verses) + PER_PAGE - 1) // PER_PAGE)
        page = max(1, min(page, total_pages))

        start_idx = (page - 1) * PER_PAGE
        page_verses = verses[start_idx : start_idx + PER_PAGE]

        votd_service = VOTDService(services.supabase)
        tasks = [
            votd_service.fetch_bible_text(v.get("verse_reference") or v.get("reference"), translation)
            for v in page_verses
        ]
        fetched_texts = await asyncio.gather(*tasks, return_exceptions=True)

        parts = [f"<b>🔖 My Saved Verses</b> (Page {page} of {total_pages})"]

        for v, text in zip(page_verses, fetched_texts):
            ref = v.get("verse_reference") or v.get("reference")
            if isinstance(text, Exception) or not text:
                text = "Could not fetch verse text."

            parts.append(f"<b>{ref}</b> ({translation.upper()})")
            if len(text) > 150:
                parts.append(f"<blockquote expandable>{text}</blockquote>")
            else:
                parts.append(f"<blockquote>{text}</blockquote>")

        reply_text = "\n\n".join(parts)

        inline_kb = []
        nav_row = []
        if page > 1:
            nav_row.append(InlineKeyboardButton(text="‹ Prev", callback_data=SavedVersesPage(page=page-1).pack()))

        nav_row.append(InlineKeyboardButton(text=f"{page} / {total_pages}", callback_data="global_ignore"))

        if page < total_pages:
            nav_row.append(InlineKeyboardButton(text="Next ›", callback_data=SavedVersesPage(page=page+1).pack()))

        inline_kb.append(nav_row)
        markup = InlineKeyboardMarkup(inline_keyboard=inline_kb)

        if is_callback:
            await reply_target.edit_text(reply_text, parse_mode="HTML", reply_markup=markup)
        else:
            await reply_target.answer(reply_text, parse_mode="HTML", reply_markup=markup)

    # -------------------------------------------------------------------------
    # ROW 3 SETTINGS BUTTON: 🌐 Translation / /translation
    # -------------------------------------------------------------------------
    @router.message(F.text == "Translation")
    @router.callback_query(F.data == "theo_translation_menu")
    async def translation_menu_handler(event: Message | CallbackQuery, services: ServiceContainer) -> None:
        is_callback = isinstance(event, CallbackQuery)
        message = event.message if is_callback else event

        if is_callback:
            await event.answer()

        user = await services.identity.resolve_telegram_user(event.from_user)
        state = await services.users.get_user_state(user["id"], "theo")
        active_trans = state.get("translation", "kjv")

        markup = build_translation_selection_keyboard(active_trans=active_trans)
        await message.answer(TRANSLATION_DESCRIPTIONS, parse_mode="HTML", reply_markup=markup)

    @router.callback_query(F.data.startswith("theo_set_trans_"))
    async def set_translation_callback(callback: CallbackQuery, services: ServiceContainer) -> None:
        if callback.message.chat.type != "private":
            await callback.answer()
            return

        trans_code = callback.data.replace("theo_set_trans_", "").lower()
        if trans_code not in VALID_TRANSLATIONS:
            await callback.answer("Invalid translation option.", show_alert=True)
            return

        user = await services.identity.resolve_telegram_user(callback.from_user)
        state = await services.users.get_user_state(user["id"], "theo")
        state["translation"] = trans_code
        await services.users.set_user_state(user["id"], "theo", state)

        await callback.answer(f"Translation updated to {trans_code.upper()}.")
        await callback.message.edit_text(
            f"✅ Translation updated to <b>{trans_code.upper()}</b>.",
            parse_mode="HTML"
        )

    @router.message(Command("translation"))
    async def set_translation_command(message: Message, services: ServiceContainer) -> None:
        if message.chat.type != "private":
            return

        parts = message.text.split(maxsplit=1) if message.text else []
        if len(parts) < 2:
            user = await services.identity.resolve_telegram_user(message.from_user)
            state = await services.users.get_user_state(user["id"], "theo")
            active_trans = state.get("translation", "kjv")
            await message.answer(
                TRANSLATION_DESCRIPTIONS,
                parse_mode="HTML",
                reply_markup=build_translation_selection_keyboard(active_trans=active_trans),
            )
            return

        translation = parts[1].strip().lower()
        if translation not in VALID_TRANSLATIONS:
            options = ", ".join(sorted(VALID_TRANSLATIONS)).upper()
            await message.answer(f"Invalid translation. Choose from: {options}")
            return

        user = await services.identity.resolve_telegram_user(message.from_user)
        state = await services.users.get_user_state(user["id"], "theo")
        state["translation"] = translation
        await services.users.set_user_state(user["id"], "theo", state)
        await message.answer(
            f"✅ Translation updated to <b>{translation.upper()}</b>.",
            parse_mode="HTML",
            reply_markup=build_theo_reply_keyboard(),
        )

    # -------------------------------------------------------------------------
    # SUBSCRIPTION COMMANDS
    # -------------------------------------------------------------------------
    @router.message(Command("subscribe"))
    async def subscribe_command(message: Message, services: ServiceContainer) -> None:
        if message.chat.type != "private":
            return

        user = await services.identity.resolve_telegram_user(message.from_user)
        existing_sub = await services.users.get_subscription(user["id"], "theo", "daily_devotional")
        if existing_sub and existing_sub.get("enabled"):
            await message.answer(
                "You're already subscribed to the 6:00 AM Daily Verse.",
                reply_markup=build_theo_reply_keyboard(),
            )
            return

        await services.users.set_subscription(
            user_id=user["id"],
            bot_name="theo",
            subscription_type="daily_devotional",
            enabled=True,
        )
        await message.answer(
            "✅ Subscribed! You'll receive a fresh verse every morning at 6:00 AM.",
            reply_markup=build_theo_reply_keyboard(),
        )

    @router.message(Command("unsubscribe"))
    async def unsubscribe_command(message: Message, services: ServiceContainer) -> None:
        if message.chat.type != "private":
            return

        user = await services.identity.resolve_telegram_user(message.from_user)
        await services.users.set_subscription(
            user_id=user["id"],
            bot_name="theo",
            subscription_type="daily_devotional",
            enabled=False,
        )
        await message.answer(
            "Daily verse reminders are paused. Send /subscribe anytime to turn them back on.",
            reply_markup=build_theo_reply_keyboard(),
        )

    # -------------------------------------------------------------------------
    # VERSE CALLBACK ACTIONS (Save / Compare Menu / Switch Translation / Back)
    # -------------------------------------------------------------------------
    @router.callback_query(VerseAction.filter(F.action == "save"))
    async def handle_save_verse(
        callback: CallbackQuery, callback_data: VerseAction, services: ServiceContainer
    ) -> None:
        user = await services.identity.resolve_telegram_user(callback.from_user)
        reference = callback_data.reference.replace("_", " ")
        translation = (callback_data.trans or "kjv").lower()
        try:
            text = await VOTDService(services.supabase).fetch_bible_text(reference, translation)
        except Exception:
            text = None
        saved = await services.users.save_verse(
            user_id=user["id"],
            bot_name="theo",
            reference=reference,
            category=callback_data.category,
            verse_text=text or "",
            translation=translation.upper(),
        )
        if saved:
            await callback.answer(f"Saved {reference} ({translation.upper()}) ✓", show_alert=False)
        else:
            await callback.answer(f"{reference} is already saved", show_alert=False)

        if callback.message and callback.message.chat.type == "private":
            is_compare_drawer = bool(
                callback.message.reply_markup
                and callback.message.reply_markup.inline_keyboard
                and len(callback.message.reply_markup.inline_keyboard[0]) == 4
            )
            if is_compare_drawer:
                markup = build_verse_compare_drawer(
                    category=callback_data.category,
                    reference=reference,
                    active_trans=translation,
                    is_group=False,
                    is_saved=True,
                )
            else:
                markup = build_verse_actions_keyboard(
                    category=callback_data.category,
                    reference=reference,
                    is_group=False,
                    trans=translation,
                    is_saved=True,
                )
            try:
                await callback.message.edit_reply_markup(reply_markup=markup)
            except Exception:
                pass

    @router.callback_query(VerseAction.filter(F.action == "compare_menu"))
    async def handle_compare_menu(
        callback: CallbackQuery, callback_data: VerseAction
    ) -> None:
        reference = callback_data.reference.replace("_", " ")
        is_group = callback.message.chat.type != "private"
        bot_me = await callback.bot.get_me()
        markup = build_verse_compare_drawer(
            category=callback_data.category,
            reference=reference,
            active_trans=callback_data.trans,
            is_group=is_group,
            bot_username=bot_me.username
        )
        try:
            await callback.message.edit_reply_markup(reply_markup=markup)
            await callback.answer("Select a translation to compare:")
        except Exception:
            await callback.answer()

    @router.callback_query(VerseAction.filter(F.action == "switch_trans"))
    async def handle_switch_trans(
        callback: CallbackQuery, callback_data: VerseAction, services: ServiceContainer
    ) -> None:
        reference = callback_data.reference.replace("_", " ")
        target_trans = callback_data.trans.lower()

        votd_service = VOTDService(services.supabase)
        text = await votd_service.fetch_bible_text(reference, target_trans)
        if text:
            header = f"<b>{reference} ({target_trans.upper()})</b>"
            blockquote = f"<blockquote expandable>{text}</blockquote>" if len(text) > 150 else f"<blockquote>{text}</blockquote>"
            reply_text = f"{header}\n{blockquote}"

            is_group = callback.message.chat.type != "private"
            bot_me = await callback.bot.get_me()
            markup = build_verse_compare_drawer(
                category=callback_data.category,
                reference=reference,
                active_trans=target_trans,
                is_group=is_group,
                bot_username=bot_me.username
            )
            try:
                await callback.message.edit_text(reply_text, parse_mode="HTML", reply_markup=markup)
                await callback.answer(f"Switched to {target_trans.upper()}")
            except Exception:
                await callback.answer()
        else:
            await callback.answer(f"Failed to fetch {target_trans.upper()} translation.", show_alert=True)

    @router.callback_query(VerseAction.filter(F.action == "back"))
    async def handle_back_to_verse(
        callback: CallbackQuery, callback_data: VerseAction
    ) -> None:
        reference = callback_data.reference.replace("_", " ")
        is_group = callback.message.chat.type != "private"
        bot_me = await callback.bot.get_me()
        markup = build_verse_actions_keyboard(
            category=callback_data.category,
            reference=reference,
            is_group=is_group,
            bot_username=bot_me.username,
            trans=callback_data.trans
        )
        try:
            await callback.message.edit_reply_markup(reply_markup=markup)
            await callback.answer()
        except Exception:
            await callback.answer()

    # -------------------------------------------------------------------------
    # INLINE QUERY HANDLER (@botname <scripture> in any chat, group, or channel)
    # -------------------------------------------------------------------------
    @router.inline_query()
    async def inline_query_handler(inline_query: InlineQuery, services: ServiceContainer) -> None:
        query = inline_query.query.strip()
        if not query:
            return

        refs = find_scripture_references(query)
        if not refs:
            return

        translation = "kjv"
        try:
            user = await services.identity.resolve_telegram_user(inline_query.from_user)
            state = await services.users.get_user_state(user["id"], "theo")
            translation = state.get("translation", "kjv")
        except Exception:
            translation = "kjv"

        votd_service = VOTDService(services.supabase)
        results: list[InlineQueryResultArticle] = []

        for ref in refs:
            try:
                text = await asyncio.wait_for(
                    votd_service.fetch_bible_text(ref.reference, translation),
                    timeout=3.0,
                )
            except asyncio.TimeoutError:
                continue

            if not text:
                continue

            header = f"<b>{ref.reference} ({translation.upper()})</b>"
            blockquote = (
                f"<blockquote expandable>{text}</blockquote>"
                if ref.is_range or len(text) > 150
                else f"<blockquote>{text}</blockquote>"
            )
            full_message = f"{header}\n{blockquote}"

            results.append(
                InlineQueryResultArticle(
                    id=f"ref_{ref.reference.replace(' ', '_').replace(':', '')}",
                    title=f"{ref.reference} ({translation.upper()})",
                    description=(text[:100] + "...") if len(text) > 100 else text,
                    input_message_content=InputTextMessageContent(
                        message_text=full_message,
                        parse_mode="HTML",
                    ),
                )
            )

        if results:
            await inline_query.answer(results, cache_time=3600)

    # -------------------------------------------------------------------------
    # FALLBACK SCRIPTURE DETECTION (Catch-all for text containing scriptures)
    # -------------------------------------------------------------------------
    @router.message(F.text)
    async def scripture_detection_handler(message: Message, services: ServiceContainer) -> None:
        await handle_bible_detection(message, services)

    return router
