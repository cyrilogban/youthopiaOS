import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from gateway.app.models import (
    SaveVerseRequest,
    UserSettings,
    VerseReferenceRequest,
    normalize_translation_code,
)
from gateway.app.rate_limit import SlidingWindowRateLimiter


def test_translation_whitelist_normalizes_case():
    assert normalize_translation_code("kjv") == "KJV"
    assert normalize_translation_code(" web ") == "WEB"
    assert UserSettings(translation="asv").translation == "ASV"
    assert SaveVerseRequest(
        verse_reference="John 3:16", verse_text="For God so loved...", translation="bbe"
    ).translation == "BBE"


@pytest.mark.parametrize("bad", ["", "NIV", "ESV", "KJV; drop table", None])
def test_translation_whitelist_rejects_unknown_values(bad):
    with pytest.raises(ValueError):
        normalize_translation_code(bad)


def test_settings_rejects_unknown_translation():
    with pytest.raises(ValidationError):
        UserSettings(translation="NIV")


def test_request_length_limits():
    with pytest.raises(ValidationError):
        VerseReferenceRequest(verse_reference="")
    with pytest.raises(ValidationError):
        VerseReferenceRequest(verse_reference="J" * 121)
    with pytest.raises(ValidationError):
        SaveVerseRequest(verse_reference="John 3:16", verse_text="")
    with pytest.raises(ValidationError):
        SaveVerseRequest(verse_reference="John 3:16", verse_text="x" * 4001)


def test_sliding_window_rate_limiter_blocks_and_recovers():
    now = [100.0]
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60, clock=lambda: now[0])

    limiter.check("user-1")
    limiter.check("user-1")
    with pytest.raises(HTTPException) as exc_info:
        limiter.check("user-1")
    assert exc_info.value.status_code == 429
    assert exc_info.value.headers["Retry-After"] == "60"

    # Another user has an independent budget.
    limiter.check("user-2")

    # After the window passes the first user can write again.
    now[0] += 61
    limiter.check("user-1")
