from __future__ import annotations

import asyncio
from typing import Any
from shared.db.supabase import SupabaseGateway


class TheoFeedService:
    def __init__(self, db: SupabaseGateway):
        self.db = db

    async def get_featured_verses(self, limit: int = 10) -> list[dict[str, Any]]:
        """Fetch active admin-curated featured verses from Supabase."""
        def run():
            response = (
                self.db._client()
                .table("featured_verses")
                .select("*")
                .eq("is_active", True)
                .order("scheduled_date", desc=True)
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
            )
            return response.data or []

        return await asyncio.to_thread(run)

    async def log_share_event(self, user_uuid: str, verse_reference: str) -> dict[str, Any]:
        """Log a share event in analytics_events in Supabase."""
        def run():
            response = (
                self.db._client()
                .table("analytics_events")
                .insert({
                    "user_id": user_uuid,
                    "bot_name": "theo",
                    "event_name": "verse_shared",
                    "properties": {"verse_reference": verse_reference},
                })
                .execute()
            )
            return response.data[0] if response.data else {}

        return await asyncio.to_thread(run)
