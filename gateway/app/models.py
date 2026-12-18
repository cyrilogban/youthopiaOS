"""Gateway data models.

Pydantic models for the FastAPI trust boundary. The bots use dataclasses/dicts,
but this is a FastAPI service — Pydantic is the native idiom here: it validates
untrusted input on parse and serializes responses for free.
"""
from __future__ import annotations

from typing import Literal
from urllib.parse import parse_qsl

from pydantic import BaseModel, Field, ValidationError, field_validator

ALLOWED_TRANSLATIONS: tuple[str, ...] = ("KJV", "ASV", "WEB", "BBE")
TranslationCode = Literal["KJV", "ASV", "WEB", "BBE"]


def normalize_translation_code(value: str | None) -> str:
    """Return an allowed uppercase translation code, or raise ValueError."""
    code = (value or "").strip().upper()
    if code not in ALLOWED_TRANSLATIONS:
        raise ValueError(f"Unsupported translation: {value!r}")
    return code


class TelegramUser(BaseModel):
    """The user Telegram embeds in initData (its WebAppUser object)."""

    id: int
    first_name: str
    last_name: str | None = None
    username: str | None = None
    language_code: str | None = None
    is_premium: bool | None = None
    photo_url: str | None = None

    @classmethod
    def from_raw_init_data(cls, raw_init_data: str) -> "TelegramUser | None":
        """Extract and validate the `user` field out of raw initData.

        Returns a validated TelegramUser, or None if the field is absent or
        malformed (e.g. missing id) — parse, don't trust.
        """
        pairs = dict(parse_qsl(raw_init_data, keep_blank_values=True))
        user_json = pairs.get("user")
        if not user_json:
            return None
        try:
            return cls.model_validate_json(user_json)
        except ValidationError:
            return None


class UserProfile(BaseModel):
    """The Theo profile for a verified user (archived community metrics are gone)."""

    display_name: str | None = None


class UserSettings(BaseModel):
    """User preferences stored in Supabase."""

    translation: TranslationCode = "KJV"
    daily_devotional: bool = True

    @field_validator("translation", mode="before")
    @classmethod
    def _normalize_translation(cls, value: object) -> str:
        return normalize_translation_code(value if isinstance(value, str) else None)


class VotdItem(BaseModel):
    """Verse of the Day entry."""

    reference: str
    text: str
    translation: str = "KJV"


class FeaturedVerseItem(BaseModel):
    id: str | None = None
    verse_reference: str
    verse_text: str
    translation: str = "KJV"
    scheduled_date: str | None = None
    style_override: int | None = None


class VerseReferenceRequest(BaseModel):
    verse_reference: str = Field(min_length=1, max_length=120)


class SaveVerseRequest(VerseReferenceRequest):
    verse_text: str = Field(min_length=1, max_length=4000)
    translation: TranslationCode = "KJV"

    @field_validator("translation", mode="before")
    @classmethod
    def _normalize_translation(cls, value: object) -> str:
        return normalize_translation_code(value if isinstance(value, str) else None)


class LikeVerseRequest(VerseReferenceRequest):
    pass


class ShareVerseRequest(VerseReferenceRequest):
    pass

