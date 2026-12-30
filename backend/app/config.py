"""All settings come from environment variables. Secrets never leave the backend."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    gemini_api_key: str = ""
    # Talent Hunt keys work only through this address. Set it to an empty value to use a key from Google directly.
    gemini_base_url: str = "https://fde-talent-hunt-geminikeys.onrender.com"
    jobs_mcp_url: str = ""
    database_url: str = "sqlite+aiosqlite:///./local.db"
    session_secret: str = ""
    admin_password: str = ""
    cron_secret: str = ""
    allowed_origins: str = "http://localhost:3000"

    model: str = "gemini-3.1-flash-lite"  # every step
    fallback_model: str = "gemini-3.5-flash-lite"  # only when the first is overloaded or over its limit

    # Stand-in model and sample jobs, for working on the UI without keys.
    stub_mode: bool = False

    messages_per_minute: int = 6  # the key allows 30 requests a minute, and a question needs at least 3
    messages_per_day: int = 150
    daily_budget_usd: float = 0.25  # the key has $0.55 a month
    max_upload_bytes: int = 4 * 1024 * 1024  # Vercel accepts request bodies up to 4.5 MB
    quiet_minutes: int = 3  # how long a chat is idle before its sentiment is judged

    @property
    def origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()]

    def missing(self) -> list[str]:
        """Names of required settings that are not set."""
        required = {"SESSION_SECRET": self.session_secret, "ADMIN_PASSWORD": self.admin_password}
        if not self.stub_mode:
            required |= {"GEMINI_API_KEY": self.gemini_api_key, "JOBS_MCP_URL": self.jobs_mcp_url}
        return [name for name, value in required.items() if not value]


@lru_cache
def get_settings() -> Settings:
    return Settings()
