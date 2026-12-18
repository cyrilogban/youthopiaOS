from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.identity import IdentityResolver
from shared.db.mongo import TelemetryMongoGateway
from shared.db.supabase import SupabaseGateway
from shared.services.admin_service import AdminService
from shared.services.chat_service import ChatService
from shared.services.moderation_service import ModerationService
from shared.services.rank_service import RankService
from shared.services.user_service import UserService
from shared.services.xp_service import XPService


@dataclass(slots=True)
class ServiceContainer:
    supabase: SupabaseGateway
    telemetry: TelemetryMongoGateway
    users: UserService
    identity: IdentityResolver
    chats: ChatService
    xp: XPService
    moderation: ModerationService
    admin: AdminService
    ranks: RankService = RankService()
    app_config: Any = None


def build_services(supabase: SupabaseGateway, telemetry: TelemetryMongoGateway) -> ServiceContainer:
    users = UserService(supabase)
    return ServiceContainer(
        supabase=supabase,
        telemetry=telemetry,
        users=users,
        identity=IdentityResolver(users),
        chats=ChatService(supabase),
        xp=XPService(supabase),
        moderation=ModerationService(supabase),
        admin=AdminService(supabase),
        ranks=RankService(),
    )
