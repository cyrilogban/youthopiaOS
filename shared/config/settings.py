import os
from dotenv import load_dotenv

# Load environment variables from .env
load_dotenv()


def resolve_is_production(env_value: str, render_flag: str | None = None) -> bool:
    """Decide whether production enforcement is active (fail-closed).

    - explicit ``production``/``prod`` -> production
    - explicit ``development``/``dev`` -> production if hosted on Render,
      otherwise local development
    - any other explicit value (e.g. ``staging`` or a typo) -> production
    - unset -> production only on Render; local machines stay development
    """
    env = (env_value or "").strip().lower()
    on_render = bool(render_flag)
    if env in ("development", "dev"):
        return on_render
    if env:
        return True
    return on_render


class Settings:
    # Runtime environment: set ENV=production on Render (or let RENDER auto-detect
    # it). Local runs default to development only when not running on Render.
    ENV: str = os.getenv("ENV", os.getenv("APP_ENV", ""))

    # Dev-only mock login (hash=dev-mock-hash). Requires BOTH local development
    # mode AND this explicit opt-in; production ignores it entirely.
    ALLOW_DEV_MOCK: bool = os.getenv("ALLOW_DEV_MOCK", "").strip().lower() in {
        "1", "true", "yes", "on"
    }

    # Bot Token (Theo-only repository)
    THEO_BOT_TOKEN: str = os.getenv("THEO_BOT_TOKEN", "")

    # Supabase (Primary Database)
    SUPABASE_URL: str = os.getenv("SUPABASE_URL", "")
    SUPABASE_KEY: str = os.getenv("SUPABASE_KEY", "")

    # MongoDB (Optional Secondary Database)
    MONGO_URI: str = os.getenv("MONGO_URI", "")
    MONGO_DATABASE: str = os.getenv("MONGO_DATABASE", "youthopiaos")
    COMMUNITY_FEATURES_ENABLED: bool = os.getenv("COMMUNITY_FEATURES_ENABLED", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }

    @property
    def is_production(self) -> bool:
        """Whether verification is hard-enforced and the dev mock is disabled."""
        return resolve_is_production(self.ENV, os.getenv("RENDER"))


settings = Settings()
