from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from threading import RLock
from typing import Literal
from urllib.parse import urlsplit

from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
SETTINGS_FILE = DATA_DIR / "settings.json"
load_dotenv(PROJECT_ROOT / ".env", override=False)


class AppSettings(BaseModel):
    preferred_provider: Literal["auto", "groq", "ollama"] = "auto"
    fallback_enabled: bool = True
    groq_model: str = "openai/gpt-oss-20b"
    ollama_model: str = "llama3.2:3b"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    ollama_base_url: str = "http://127.0.0.1:11434"
    temperature: float = Field(default=0.65, ge=0, le=2)
    max_tokens: int = Field(default=1024, ge=64, le=8192)

    @field_validator("groq_model", "ollama_model")
    @classmethod
    def validate_model_name(cls, value: str) -> str:
        value = value.strip()
        if not value or len(value) > 160:
            raise ValueError("Model names must contain 1 to 160 characters")
        return value

    @field_validator("groq_base_url")
    @classmethod
    def validate_groq_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("Groq API URLs must use HTTPS")
        if parsed.username or parsed.password:
            raise ValueError("Provider URLs cannot contain credentials")
        if len(value) > 300:
            raise ValueError("Provider URL is too long")
        return value

    @field_validator("ollama_base_url")
    @classmethod
    def validate_ollama_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("Ollama URL must use HTTP or HTTPS")
        if parsed.username or parsed.password:
            raise ValueError("Provider URLs cannot contain credentials")
        if parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Use HTTPS for non-local Ollama endpoints")
        if len(value) > 300:
            raise ValueError("Provider URL is too long")
        return value


class SettingsStore:
    """Persistent non-secret settings; credentials always come from the environment."""

    def __init__(self, path: Path = SETTINGS_FILE) -> None:
        self.path = path
        self._lock = RLock()
        self._settings = self._load()

    @staticmethod
    def _environment_defaults() -> dict:
        return {
            "groq_base_url": os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1"),
            "ollama_base_url": os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
        }

    def _load(self) -> AppSettings:
        data = self._environment_defaults()
        try:
            data.update(json.loads(self.path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            pass
        except (json.JSONDecodeError, OSError, TypeError) as exc:
            raise RuntimeError(f"Could not read settings file {self.path}: {exc}") from exc
        return AppSettings.model_validate(data)

    def get(self) -> AppSettings:
        with self._lock:
            return self._settings.model_copy(deep=True)

    def update(self, patch: dict) -> AppSettings:
        allowed = set(AppSettings.model_fields)
        unknown = set(patch) - allowed
        if unknown:
            raise ValueError(f"Unknown setting: {', '.join(sorted(unknown))}")
        with self._lock:
            updated = AppSettings.model_validate({**self._settings.model_dump(), **patch})
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(prefix="settings-", suffix=".tmp", dir=self.path.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(updated.model_dump(), handle, indent=2)
                    handle.write("\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temp_name, self.path)
            finally:
                if os.path.exists(temp_name):
                    os.unlink(temp_name)
            self._settings = updated
            return updated.model_copy(deep=True)


settings_store = SettingsStore()


def groq_api_key() -> str | None:
    return os.getenv("GROQ_API_KEY") or None
