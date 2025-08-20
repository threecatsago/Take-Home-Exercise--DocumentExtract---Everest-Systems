from __future__ import annotations
import os
from pathlib import Path
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[1]
API_KEYS_FILE = ROOT_DIR / "api_keys.txt"


def _load_key_from_file(key: str) -> Optional[str]:
    if not API_KEYS_FILE.exists():
        return None
    try:
        for line in API_KEYS_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                k, v = line.split("=", 1)
                if k.strip() == key:
                    return v.strip()
    except Exception:
        return None
    return None


class Settings(BaseSettings):
    OPENAI_API_KEY: str | None = None
    OPENROUTER_API_KEY: str | None = None
    MINERU_API_KEY: str | None = None

    OPENAI_API_URL: str = "https://api.openai.com/v1/chat/completions"
    OPENROUTER_API_URL: str = "https://openrouter.ai/api/v1/chat/completions"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    def resolve_secrets(self) -> None:
        if not self.OPENAI_API_KEY:
            self.OPENAI_API_KEY = os.getenv("OPENAI_API_KEY") or _load_key_from_file("OPENAI_API_KEY")
        if not self.OPENROUTER_API_KEY:
            self.OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY") or _load_key_from_file("OPENROUTER_API_KEY")
        if not self.MINERU_API_KEY:
            self.MINERU_API_KEY = os.getenv("MINERU_API_KEY") or _load_key_from_file("MINERU_API_KEY")


settings = Settings()
settings.resolve_secrets()