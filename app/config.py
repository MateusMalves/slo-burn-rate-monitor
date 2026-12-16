from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./slo.db")
    api_key: str | None = os.getenv("API_KEY") or None


settings = Settings()
