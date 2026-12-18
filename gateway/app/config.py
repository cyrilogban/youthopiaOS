"""Gateway configuration — the set of bot tokens the gateway trusts.

Theo is the only active bot. Archived bot tokens (Lusy, Pete, Eddy, Susy) are
NOT trusted by the Mini App gateway: only THEO_BOT_TOKEN can sign initData.

Secrets come from the existing shared settings (loaded once from the repo-root
.env). We do NOT re-read the environment here — single source of truth.
"""
from shared.config.settings import settings

# Production hard-enforces verification: forged/stale initData is rejected and
# the dev-mock bypass is ignored. Development requires an explicit opt-in
# (ALLOW_DEV_MOCK=true) in addition to not being in production.
IS_PRODUCTION: bool = settings.is_production
ALLOW_DEV_MOCK: bool = settings.ALLOW_DEV_MOCK

# bot name -> token, for every bot that actually has a token configured.
# Blank tokens are excluded so the gateway never validates against an empty secret.
BOT_TOKENS: dict[str, str] = {}
_theo_token = (settings.THEO_BOT_TOKEN or "").strip()
if _theo_token:
    BOT_TOKENS["theo"] = _theo_token
