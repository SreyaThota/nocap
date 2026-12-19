"""What the API and the worker read from the environment (.env.example lists every name)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path


class SettingsError(Exception):
    """A variable is missing or has a value that cannot be used. The message names the variable."""


@dataclass(frozen=True)
class Settings:
    database_url: str
    storage_dir: Path
    kosit_url: str
    retention: timedelta
    uploads_per_minute: int

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> Settings:
        url = env.get("DATABASE_URL", "").strip()
        if not url:
            raise SettingsError("DATABASE_URL is not set (see .env.example)")
        storage = env.get("NOCAP_STORAGE_DIR", "").strip()
        hours = _positive(env.get("NOCAP_RETENTION_HOURS", ""), 24, "NOCAP_RETENTION_HOURS")
        per_minute = _positive(env.get("NOCAP_UPLOADS_PER_MINUTE", ""), 10, "NOCAP_UPLOADS_PER_MINUTE")
        return cls(
            database_url=url,
            storage_dir=Path(storage) if storage else Path.home() / ".cache" / "nocap" / "uploads",
            kosit_url=env.get("KOSIT_VALIDATOR_URL", "").strip() or "http://localhost:8081",
            retention=timedelta(hours=hours),
            uploads_per_minute=per_minute,
        )


def _positive(value: str, default: int, name: str) -> int:
    value = value.strip()
    if not value:
        return default
    if not value.isdecimal() or int(value) < 1:
        raise SettingsError(f"{name} must be a whole number of at least 1")
    return int(value)
