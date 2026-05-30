"""
Интерактивная настройка: спрашивает значения через input() и записывает .env.
Используется как из install.sh, так и автоматически из main.py при отсутствии конфига.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Callable, Optional

ENV_PATH = Path(__file__).parent / ".env"


def _prompt(
    label: str,
    default: Optional[str] = None,
    validate: Optional[Callable[[str], Optional[str]]] = None,
    allow_empty: bool = False,
) -> str:
    """
    Унифицированный prompt: подставляет default, валидирует ввод, повторяет до успеха.
    validate(value) -> None если всё ок, иначе строка с описанием ошибки.
    """
    suffix = f" [{default}]" if default not in (None, "") else ""
    while True:
        try:
            value = input(f"{label}{suffix}: ").strip()
        except EOFError:
            print("\n[!] Прервано (EOF). Завершаю.", file=sys.stderr)
            sys.exit(1)
        if not value and default is not None:
            value = default
        if not value and not allow_empty:
            print("    Значение обязательно. Повтори ввод.")
            continue
        if validate and value:
            err = validate(value)
            if err:
                print(f"    Ошибка: {err}")
                continue
        return value


def _validate_int(v: str) -> Optional[str]:
    return None if v.lstrip("-").isdigit() else "ожидалось целое число"


def _validate_token(v: str) -> Optional[str]:
    # Формат telegram токена: <digits>:<alnum_-_>{30+}
    return (
        None
        if re.fullmatch(r"\d+:[A-Za-z0-9_-]{30,}", v)
        else "не похоже на Telegram bot token (формат 123456:AAA...)"
    )


def _validate_bool(v: str) -> Optional[str]:
    return None if v.lower() in {"true", "false", "yes", "no", "y", "n", "1", "0"} else "введите true/false"


def _normalize_bool(v: str) -> str:
    return "true" if v.lower() in {"true", "yes", "y", "1"} else "false"


def _validate_url(v: str) -> Optional[str]:
    return None if re.match(r"^https?://", v) else "URL должен начинаться с http:// или https://"


def run_interactive(force: bool = False) -> Path:
    """
    Главная точка входа. Возвращает путь к созданному .env.
    Если файл существует и force=False — спрашивает подтверждение перезаписи.
    """
    if ENV_PATH.exists() and not force:
        try:
            ans = input(f"{ENV_PATH.name} уже существует. Перезаписать? [y/N]: ").strip().lower()
        except EOFError:
            ans = ""
        if ans not in {"y", "yes"}:
            print("Ничего не меняю.")
            return ENV_PATH

    print("\n=== Настройка Telegram-бота ===")
    print("Подсказки в [квадратных скобках] — значения по умолчанию (Enter, чтобы принять).\n")

    bot_token = _prompt("BOT_TOKEN (Telegram bot API token)", validate=_validate_token)
    admin_id = _prompt("ADMIN_ID (Telegram user id админа)", validate=_validate_int)
    target_url = _prompt(
        "TARGET_URL (URL целевого сайта)",
        default="https://example.com",
        validate=_validate_url,
    )
    default_phone = _prompt("DEFAULT_PHONE (номер для Fawry)", default="01000000000")
    browser_path = _prompt(
        "BROWSER_PATH (Enter — использовать встроенный Chromium)",
        default="",
        allow_empty=True,
    )
    headless_raw = _prompt("HEADLESS (true/false)", default="true", validate=_validate_bool)
    headless = _normalize_bool(headless_raw)

    content = (
        f"BOT_TOKEN={bot_token}\n"
        f"ADMIN_ID={admin_id}\n"
        f"BROWSER_PATH={browser_path}\n"
        f"DEFAULT_PHONE={default_phone}\n"
        f"HEADLESS={headless}\n"
        f"TARGET_URL={target_url}\n"
    )
    ENV_PATH.write_text(content, encoding="utf-8")
    print(f"\n[OK] Записано: {ENV_PATH}")
    return ENV_PATH


if __name__ == "__main__":
    run_interactive(force="--force" in sys.argv)
