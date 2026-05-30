"""
Настройки приложения.
- Секреты и неизменяемые параметры — через pydantic-settings из .env.
- Параметры, меняемые «на лету» из бота (путь к браузеру, телефон, headed/headless),
  хранятся в runtime_settings.json и перекрывают значения из .env.
"""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

RUNTIME_CONFIG_PATH = Path(__file__).parent / "runtime_settings.json"


class Settings(BaseSettings):
    """Базовые настройки. Загружаются один раз при старте процесса."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    BOT_TOKEN: str = Field(..., description="Telegram Bot API token")
    ADMIN_ID: int = Field(..., description="Telegram user id админа")
    BROWSER_PATH: str = Field(default="", description="Путь к executable Chromium; пусто = встроенный")
    DEFAULT_PHONE: str = Field(default="01000000000", description="Номер для Fawry по умолчанию")
    HEADLESS: bool = Field(default=True, description="Headless-режим браузера")
    TARGET_URL: str = Field(default="https://example.com", description="URL целевого сайта")


class RuntimeSettings:
    """
    Обёртка над Settings: значения, изменяемые из UI бота, читаются/пишутся в JSON.
    Делает изменения переживающими рестарт без необходимости править .env.
    """

    def __init__(self, base: Settings) -> None:
        self._base = base
        self._data: dict = self._load()

    def _load(self) -> dict:
        if RUNTIME_CONFIG_PATH.exists():
            try:
                return json.loads(RUNTIME_CONFIG_PATH.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                return {}
        return {}

    def _save(self) -> None:
        RUNTIME_CONFIG_PATH.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    # --- неизменяемые (только из .env) ---
    @property
    def bot_token(self) -> str:
        return self._base.BOT_TOKEN

    @property
    def admin_id(self) -> int:
        return self._base.ADMIN_ID

    @property
    def target_url(self) -> str:
        return self._base.TARGET_URL

    # --- изменяемые из бота ---
    @property
    def browser_path(self) -> str:
        return self._data.get("browser_path", self._base.BROWSER_PATH)

    @browser_path.setter
    def browser_path(self, value: str) -> None:
        self._data["browser_path"] = value
        self._save()

    @property
    def phone(self) -> str:
        return self._data.get("phone", self._base.DEFAULT_PHONE)

    @phone.setter
    def phone(self, value: str) -> None:
        self._data["phone"] = value
        self._save()

    @property
    def headless(self) -> bool:
        return self._data.get("headless", self._base.HEADLESS)

    @headless.setter
    def headless(self, value: bool) -> None:
        self._data["headless"] = value
        self._save()


settings = Settings()
runtime = RuntimeSettings(settings)
