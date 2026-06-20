"""Application configuration.

All settings are loaded exclusively from the environment / `.env` file via
``pydantic-settings``. Secrets are never hardcoded (PRD §4.4).
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Strongly-typed application settings sourced from the environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ── Telegram ──────────────────────────────────────────────────────────
    telegram_bot_token: str = ""

    # ── Core API auth ─────────────────────────────────────────────────────
    api_key: str = ""

    # ── Bot user auth ─────────────────────────────────────────────────────
    # Comma-separated Telegram chat IDs that are auto-authorized (the owner).
    authorized_chat_ids: str = ""
    # Shared passphrase for /authenticate; empty disables passphrase auth.
    auth_password: str = ""

    # ── Database ──────────────────────────────────────────────────────────
    database_url: str = "sqlite+aiosqlite:///./notifications.db"

    # ── AI companion ──────────────────────────────────────────────────────
    openai_api_key: str = ""
    openai_base_url: str | None = None
    openai_model: str = "gpt-4o"
    openai_vision_enabled: bool = True

    # ── Limits & safety ───────────────────────────────────────────────────
    max_message_chars: int = 4000
    max_media_bytes: int = 10 * 1024 * 1024  # 10 MB
    chat_history_window: int = 12

    # ── Resilience ────────────────────────────────────────────────────────
    webhook_max_retries: int = 3
    http_timeout_seconds: float = 15.0
    notify_rate_limit_per_minute: int = 60

    # ── Server ────────────────────────────────────────────────────────────
    core_host: str = "0.0.0.0"
    core_port: int = 8000

    # ── MCP server ────────────────────────────────────────────────────────
    mcp_core_base_url: str = "http://127.0.0.1:8000"
    mcp_transport: str = "stdio"
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8001

    @property
    def authorized_chat_id_set(self) -> frozenset[str]:
        """Parsed allowlist of chat IDs that are authorized without a passphrase."""
        return frozenset(
            piece.strip()
            for piece in self.authorized_chat_ids.split(",")
            if piece.strip()
        )

    @property
    def allowed_image_mime_types(self) -> frozenset[str]:
        """MIME types permitted for multimodal media (PRD §4.2)."""
        return frozenset({"image/jpeg", "image/png", "image/webp"})


@lru_cache
def get_settings() -> Settings:
    """Return a cached singleton ``Settings`` instance."""
    return Settings()
