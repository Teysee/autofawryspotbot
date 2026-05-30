#!/usr/bin/env bash
# install.sh — установка зависимостей и интерактивная настройка для Linux VPS.
#
# Использование (внутри уже склонированного репозитория):
#   bash install.sh
#
# Шаги:
#   1. Проверка Python >= 3.10
#   2. Создание venv в .venv
#   3. pip install -r requirements.txt
#   4. python -m playwright install chromium
#   5. (опционально) sudo playwright install-deps
#   6. python configure.py  -> запрашивает BOT_TOKEN, ADMIN_ID и т.д., пишет .env

set -euo pipefail

# Цветовая разметка
B="\033[1m"; G="\033[32m"; Y="\033[33m"; R="\033[31m"; N="\033[0m"

say()  { printf "${B}==>${N} %s\n" "$*"; }
ok()   { printf "${G}[OK]${N} %s\n" "$*"; }
warn() { printf "${Y}[!]${N}  %s\n" "$*"; }
fail() { printf "${R}[X]${N}  %s\n" "$*" >&2; exit 1; }

# Переходим в директорию скрипта (на случай запуска из другого места).
cd "$(dirname "$(readlink -f "$0")")"

# --- 1. Python ---
say "Проверяю Python..."
if ! command -v python3 >/dev/null 2>&1; then
    fail "python3 не найден. Установи Python 3.10+ (apt install python3 python3-venv python3-pip)."
fi

PY_VERSION=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
PY_MAJOR=$(echo "$PY_VERSION" | cut -d. -f1)
PY_MINOR=$(echo "$PY_VERSION" | cut -d. -f2)
if [ "$PY_MAJOR" -lt 3 ] || { [ "$PY_MAJOR" -eq 3 ] && [ "$PY_MINOR" -lt 10 ]; }; then
    fail "Нужен Python 3.10+; найден $PY_VERSION."
fi
ok "Python $PY_VERSION"

# --- 2. venv ---
if [ ! -d ".venv" ]; then
    say "Создаю виртуальное окружение в .venv ..."
    python3 -m venv .venv
    ok "venv создан"
else
    ok ".venv уже существует"
fi
# shellcheck disable=SC1091
source .venv/bin/activate

# --- 3. pip + зависимости ---
say "Обновляю pip и ставлю зависимости..."
pip install --upgrade pip >/dev/null
pip install -r requirements.txt
ok "Python-зависимости установлены"

# --- 4. Playwright Chromium ---
say "Устанавливаю Chromium для Playwright..."
python -m playwright install chromium
ok "Chromium установлен"

# --- 5. Системные библиотеки Chromium (apt) ---
if command -v sudo >/dev/null 2>&1; then
    say "Пробую поставить системные библиотеки для Chromium (нужны sudo)..."
    if sudo -n true 2>/dev/null; then
        python -m playwright install-deps chromium || warn "install-deps завершился с ошибкой — продолжаю"
    else
        warn "sudo требует пароль. Запусти вручную: sudo $(pwd)/.venv/bin/python -m playwright install-deps chromium"
    fi
else
    warn "sudo не найден. Если не запускается — установи системные библиотеки руками."
fi

# --- 6. Интерактивная настройка ---
say "Запускаю интерактивную настройку .env ..."
python configure.py
ok "Установка завершена"

cat <<EOF

${B}Запуск бота:${N}
  source .venv/bin/activate
  python main.py

${B}Перенастройка позже:${N}
  source .venv/bin/activate
  python configure.py --force
EOF
