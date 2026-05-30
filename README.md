# tg-fawry-bot

Telegram-бот на aiogram 3 + Playwright: автоматизирует сценарий «логин по коду → одноразовый тариф на 1 месяц → оплата через Fawry Pay → выдача Reference Code».

Бот рассчитан на Linux VPS, работает headless, управляется одним админом через inline-меню. Параллельные запуски браузера исключены (`asyncio.Queue` + один воркер).

---

## Установка с GitHub

```bash
git clone https://github.com/<ВАШ_ЮЗЕР>/tg-fawry-bot.git
cd tg-fawry-bot
bash install.sh
```

`install.sh` поднимает venv, ставит зависимости и Chromium, после чего запускает интерактивный диалог и спрашивает прямо в терминале:

```
=== Настройка Telegram-бота ===
BOT_TOKEN (Telegram bot API token): 123456:AAA...
ADMIN_ID (Telegram user id админа): 111222333
TARGET_URL (URL целевого сайта) [https://example.com]: https://example.com/login
DEFAULT_PHONE (номер для Fawry) [01000000000]:
BROWSER_PATH (Enter — использовать встроенный Chromium):
HEADLESS (true/false) [true]:
[OK] Записано: /root/tg-fawry-bot/.env
```

Все введённые значения сохраняются в локальный `.env` (он добавлен в `.gitignore`, на GitHub не уходит).

### Требования

- Linux + `sudo` (для `playwright install-deps`)
- Python 3.10+
- Открытый исходящий доступ к Telegram API и целевому сайту

---

## Запуск

```bash
source .venv/bin/activate
python main.py
```

Если `.env` отсутствует, `main.py` сам запустит интерактивную настройку.

В Telegram: `/start` от админа → главное меню (`🎯 Запустить сценарий`, `⚙️ Настройки`).

### Перенастройка позже

```bash
source .venv/bin/activate
python configure.py --force
```

---

## Запуск как systemd-сервис

`/etc/systemd/system/tg-fawry-bot.service`:

```ini
[Unit]
Description=tg-fawry-bot
After=network-online.target

[Service]
Type=simple
WorkingDirectory=/root/tg-fawry-bot
ExecStart=/root/tg-fawry-bot/.venv/bin/python main.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now tg-fawry-bot
sudo journalctl -u tg-fawry-bot -f
```

---

## Структура

```
tg-fawry-bot/
├── install.sh             # установщик для Linux VPS
├── configure.py           # интерактивный мастер настройки .env
├── requirements.txt
├── .env.example
├── .gitignore
├── config.py              # pydantic-settings + runtime_settings.json
├── handlers.py            # FSM-диалоги + меню + приёмник 2FA-кода
├── browser_bot.py         # Playwright-сценарий
├── main.py                # инициализация бота + воркер очереди
└── screenshots/           # дампы ошибок (создаётся автоматически)
```

### Изменяемые на лету настройки

`⚙️ Настройки` в боте редактирует `runtime_settings.json` (путь к браузеру, телефон, headed/headless). Изменения переживают рестарт без правки `.env`.

---

## Под что подгонять под целевой сайт

`browser_bot.py` использует максимально устойчивые локаторы (role/label/text + regex). Точечно проверь два места:

1. `_is_logged_in` — селектор виджета аккаунта (`[data-test='user-menu'], [aria-label='Account menu']`).
2. `_select_one_time_plan` — data-атрибут периода (`[data-period='1-month']`).

Остальное (логин, ввод email, поле 2FA, Fawry, телефон, кнопки «Confirm/Continue») собрано на семантических ролях и должно работать на типовых формах без правок.
