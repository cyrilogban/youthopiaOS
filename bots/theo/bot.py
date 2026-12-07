from __future__ import annotations

from core.config import BotConfig
from core.telegram_runtime import run_polling_bot
from shared.services.container import ServiceContainer
from bots.theo.router import build_theo_router


async def run_bot(config: BotConfig, services: ServiceContainer) -> None:
    router = build_theo_router(description="Theo devotional bot")
    await run_polling_bot(
        config,
        services,
        description="Theo devotional bot",
        router=router,
    )
