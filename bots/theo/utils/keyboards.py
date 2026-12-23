from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from shared.utils.ui import get_open_app_inline_button
from shared.config.bot_registry import get_bot_identity

class VerseAction(CallbackData, prefix="verse", sep="|"):
    action: str  # "save", "compare_menu", "switch_trans", "back"
    category: str
    reference: str
    trans: str = "kjv"

class SavedVersesPage(CallbackData, prefix="sv_page"):
    page: int


def build_theo_welcome_inline_keyboard() -> InlineKeyboardMarkup:
    """
    Theo /start Welcome Card inline keyboard:
    [ Open App ] (primary)
    [ Search ]  [ Translation ]
    """
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                get_open_app_inline_button("theo"),
            ],
            [
                InlineKeyboardButton(text="Search", callback_data="theo_search_scripture"),
                InlineKeyboardButton(text="Translation", callback_data="theo_translation_menu"),
            ]
        ]
    )


def build_verse_actions_keyboard(
    category: str,
    reference: str,
    is_group: bool = False,
    bot_username: str = "theobiblebot",
    trans: str = "kjv",
    is_saved: bool = False,
) -> InlineKeyboardMarkup:
    """Builds the mobile-optimized inline action keyboard for verse cards:
    Row 1: [ Save ] [ Compare ]
    Row 2: [ Share ]
    """
    clean_ref = reference.replace(" ", "_")
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✓ Saved" if is_saved else "Save",
                    style=None if is_saved else "success",
                    callback_data=VerseAction(
                        action="save", 
                        category=category, 
                        reference=clean_ref,
                        trans=trans
                    ).pack()
                ),
                InlineKeyboardButton(
                    text="Compare",
                    callback_data=VerseAction(
                        action="compare_menu", 
                        category=category, 
                        reference=clean_ref,
                        trans=trans
                    ).pack()
                ),
            ],
            [
                InlineKeyboardButton(
                    text="Share",
                    switch_inline_query=reference
                ),
            ]
        ]
    )


def build_verse_compare_drawer(
    category: str,
    reference: str,
    active_trans: str = "kjv",
    is_group: bool = False,
    bot_username: str = "theobiblebot",
    is_saved: bool = False,
) -> InlineKeyboardMarkup:
    """Builds the interactive translation drawer keyboard for verse cards:
    Row 1: [ KJV ] [ ASV ] [ WEB ] [ BBE ]
    Row 2: [ ◀ Back ] [ Save ]
    """
    clean_ref = reference.replace(" ", "_")
    available_trans = ["kjv", "asv", "web", "bbe"]
    trans_buttons = []

    for t in available_trans:
        is_active = t.lower() == active_trans.lower()
        trans_buttons.append(
            InlineKeyboardButton(
                text=t.upper(),
                style="primary" if is_active else None,
                callback_data=VerseAction(
                    action="switch_trans",
                    category=category,
                    reference=clean_ref,
                    trans=t
                ).pack()
            )
        )

    return InlineKeyboardMarkup(
        inline_keyboard=[
            trans_buttons,
            [
                InlineKeyboardButton(
                    text="◀ Back",
                    callback_data=VerseAction(
                        action="back",
                        category=category,
                        reference=clean_ref,
                        trans=active_trans
                    ).pack()
                ),
                InlineKeyboardButton(
                    text="✓ Saved" if is_saved else "Save",
                    style=None if is_saved else "success",
                    callback_data=VerseAction(
                        action="save",
                        category=category,
                        reference=clean_ref,
                        trans=active_trans
                    ).pack()
                ),
            ]
        ]
    )
