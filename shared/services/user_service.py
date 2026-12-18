from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from shared.db.supabase import SupabaseGateway


@dataclass(slots=True)
class UserService:
    db: SupabaseGateway

    async def get_user(self, user_id: str) -> dict[str, Any]:
        return await self.db.get_by_id("users", user_id)

    async def get_by_telegram_id(self, telegram_id: int) -> dict[str, Any] | None:
        account = await self.db.find_one("telegram_accounts", "telegram_id", int(telegram_id))
        if not account:
            return None
        return await self.db.get_by_id("users", account["user_id"])

    async def create_user(self, *, display_name: str | None = None) -> dict[str, Any]:
        return await self.db.insert("users", {"display_name": display_name})

    async def get_or_create_from_telegram(self, telegram: dict[str, Any]) -> dict[str, Any]:
        from datetime import datetime, timezone
        telegram_id = int(telegram["telegram_id"])
        account = await self.db.find_one("telegram_accounts", "telegram_id", telegram_id)
        
        first_name = (telegram.get("first_name") or "").strip()
        last_name = (telegram.get("last_name") or "").strip()
        full_name = f"{first_name} {last_name}".strip()
        display_name = full_name or telegram.get("username") or "YouTopian"

        if account:
            await self.db.update_by_id(
                "telegram_accounts",
                account["id"],
                {
                    "username": telegram.get("username"),
                    "first_name": telegram.get("first_name"),
                    "last_name": telegram.get("last_name"),
                    "is_bot": bool(telegram.get("is_bot", False)),
                    "last_seen_at": datetime.now(timezone.utc).isoformat(),
                },
            )
            # Ensure display_name is actively synced with current full Telegram name
            if display_name:
                await self.db.update_by_id("users", account["user_id"], {"display_name": display_name})
            return await self.db.get_by_id("users", account["user_id"])

        user = await self.create_user(display_name=display_name)
        await self.db.insert(
            "telegram_accounts",
            {
                "user_id": user["id"],
                "telegram_id": telegram_id,
                "username": telegram.get("username"),
                "first_name": telegram.get("first_name"),
                "last_name": telegram.get("last_name"),
                "is_bot": bool(telegram.get("is_bot", False)),
                "last_seen_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        await self.db.upsert(
            "user_levels",
            {"user_id": user["id"], "total_xp": 0, "level": 1},
            on_conflict="user_id",
        )
        return user

    async def backfill_user_display_names(self) -> None:
        """Backfills and syncs full display names for all existing users from telegram_accounts into users table."""
        import logging
        logger = logging.getLogger(__name__)
        try:
            accounts = await self.db.find_many("telegram_accounts", {})
            for acc in accounts:
                first = (acc.get("first_name") or "").strip()
                last = (acc.get("last_name") or "").strip()
                full_name = f"{first} {last}".strip()
                display_name = full_name or acc.get("username")
                user_id = acc.get("user_id")
                if display_name and user_id:
                    await self.db.update_by_id("users", user_id, {"display_name": display_name})
            logger.info("Successfully backfilled full display names for all existing users.")
        except Exception as e:
            logger.warning(f"Failed to backfill user display names: {e}")

    async def set_engagement_level(self, user_id: str, level: str) -> None:
        await self.db.update_by_id("users", user_id, {"engagement_level": level})

    async def save_verse(
        self,
        user_id: str,
        reference: str,
        *,
        bot_name: str = "theo",
        category: str = "general",
        verse_text: str = "",
        translation: str = "KJV",
    ) -> bool:
        """Save a verse to the canonical `saved_verses` table (keyed by users.id).

        `bot_name` and `category` are accepted for backward compatibility with
        bot callbacks but no longer stored (Theo-only, unified with the Mini App).
        Returns True if newly saved, False if already saved or on error.
        """
        try:
            existing = await self.db.find_one_multi(
                "saved_verses",
                {"user_id": user_id, "verse_reference": reference},
            )
            if existing:
                return False
            await self.db.upsert(
                "saved_verses",
                {
                    "user_id": user_id,
                    "verse_reference": reference,
                    "verse_text": verse_text or "",
                    "translation": (translation or "KJV").strip().upper(),
                },
                on_conflict="user_id,verse_reference",
            )
            return True
        except Exception:
            return False

    async def get_saved_verses(self, user_id: str, bot_name: str = "theo") -> list[dict]:
        """Return the user's saved verses from canonical `saved_verses`, newest first."""
        import asyncio
        def run() -> list[dict]:
            response = (
                self.db._client()
                .table("saved_verses")
                .select("*")
                .eq("user_id", user_id)
                .order("saved_at", desc=True)
                .execute()
            )
            rows = response.data or []
            # Compatibility alias: existing bot UI reads row["reference"].
            for row in rows:
                row.setdefault("reference", row.get("verse_reference"))
            return rows
        return await asyncio.to_thread(run)

    async def set_subscription(
        self,
        user_id: str,
        bot_name: str,
        subscription_type: str,
        *,
        enabled: bool = True,
        schedule: str | None = None,
        timezone: str = "UTC",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await self.db.upsert(
            "user_subscriptions",
            {
                "user_id": user_id,
                "bot_name": bot_name,
                "subscription_type": subscription_type,
                "enabled": enabled,
                "schedule": schedule,
                "timezone": timezone,
                "metadata": metadata or {},
            },
            on_conflict="user_id,bot_name,subscription_type",
        )

    async def get_leaderboard(self, limit: int = 10) -> list[dict[str, Any]]:
        """Returns the top users ordered by total_xp descending."""
        import asyncio
        def run() -> list[dict[str, Any]]:
            try:
                response = (
                    self.db._client()
                    .table("users")
                    .select("id, display_name, total_xp, level, manual_rank_id, rank_score")
                    .gt("total_xp", 0)
                    .order("total_xp", desc=True)
                    .limit(limit)
                    .execute()
                )
                return response.data or []
            except Exception:
                # Fallback if manual_rank_id column is not yet created in Supabase schema
                response = (
                    self.db._client()
                    .table("users")
                    .select("id, display_name, total_xp, level")
                    .gt("total_xp", 0)
                    .order("total_xp", desc=True)
                    .limit(limit)
                    .execute()
                )
                return response.data or []
        return await asyncio.to_thread(run)

    async def get_user_state(self, user_id: str, bot_name: str) -> dict[str, Any]:
        """Returns the user's state dict for a specific bot, defaulting to {}."""
        state_record = await self.db.find_one_multi("bot_user_state", {"user_id": user_id, "bot_name": bot_name})
        if not state_record:
            return {}
        return state_record.get("state") or {}

    async def get_subscription(self, user_id: str, bot_name: str, subscription_type: str) -> dict[str, Any] | None:
        """Get subscription record for a user."""
        return await self.db.find_one_multi(
            "user_subscriptions",
            {"user_id": user_id, "bot_name": bot_name, "subscription_type": subscription_type}
        )

    async def set_user_state(self, user_id: str, bot_name: str, state: dict[str, Any]) -> dict[str, Any]:
        """Save state dictionary for a specific user and bot."""
        return await self.db.upsert(
            "bot_user_state",
            {
                "user_id": user_id,
                "bot_name": bot_name,
                "state": state
            },
            on_conflict="user_id,bot_name"
        )

    async def get_telegram_account(self, telegram_id: int) -> dict[str, Any] | None:
        """Fetch telegram_account record by telegram_id."""
        return await self.db.find_one("telegram_accounts", "telegram_id", int(telegram_id))

    async def get_active_subscriptions(self, bot_name: str, subscription_type: str) -> list[dict[str, Any]]:
        """Get all active user subscriptions for a bot and subscription type."""
        return await self.db.find_many(
            "user_subscriptions",
            {"bot_name": bot_name, "subscription_type": subscription_type, "enabled": True}
        )

    async def get_telegram_account_by_user_id(self, user_id: str) -> dict[str, Any] | None:
        """Fetch telegram_account record by internal user UUID."""
        return await self.db.find_one("telegram_accounts", "user_id", user_id)


_default_service: UserService | None = None


def configure(service: UserService) -> None:
    global _default_service
    _default_service = service


def _service() -> UserService:
    if _default_service is None:
        raise RuntimeError("UserService has not been configured.")
    return _default_service


async def get_user(user_id: str) -> dict[str, Any]:
    return await _service().get_user(user_id)


async def create_user(*, display_name: str | None = None, **_: Any) -> dict[str, Any]:
    return await _service().create_user(display_name=display_name)


async def get_or_create_from_telegram(telegram: dict[str, Any]) -> dict[str, Any]:
    return await _service().get_or_create_from_telegram(telegram)


async def set_engagement_level(user_id: str, level: str) -> None:
    await _service().set_engagement_level(user_id, level)
