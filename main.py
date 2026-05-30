"""
Точка входа: инициализирует бота/диспетчер, создаёт asyncio.Queue для задач
и запускает единственный воркер, исключающий параллельные браузеры.

Если .env отсутствует — автоматически вызывается интерактивная настройка из configure.py.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

# Шаг 0 (до импорта config): убедимся, что .env существует.
# pydantic-settings бросит ValidationError, если BOT_TOKEN/ADMIN_ID не заданы.
_ENV_PATH = Path(__file__).parent / ".env"
if not _ENV_PATH.exists():
    print("[!] .env не найден — запускаю интерактивную настройку.\n")
    from configure import run_interactive

    run_interactive(force=True)
    print()  # отбивка перед стартом бота

from aiogram import Bot, Dispatcher  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.enums import ParseMode  # noqa: E402
from aiogram.fsm.storage.memory import MemoryStorage  # noqa: E402
from aiogram.types import FSInputFile  # noqa: E402

from browser_bot import ScenarioResult, ScenarioTask, run_scenario  # noqa: E402
from config import runtime  # noqa: E402
from handlers import clear_pending_2fa, router, set_pending_2fa  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


def _format_success(task: ScenarioTask, result: ScenarioResult) -> str:
    """Финальный отчёт для админа при успешном завершении."""
    return (
        "✅ <b>Сценарий завершён успешно</b>\n\n"
        f"<b>Платформа:</b> {task.platform}\n"
        f"<b>Session ID:</b> <code>{task.session_id}</code>\n"
        f"<b>Email:</b> {task.email}\n"
        f"<b>Reference Code:</b> <code>{result.reference_code}</code>"
    )


async def worker(queue: "asyncio.Queue[ScenarioTask]", bot: Bot) -> None:
    """
    Бесконечный воркер: по одной задаче за раз. Это гарантирует, что в любой момент
    запущен не более чем один экземпляр браузера.
    """
    while True:
        task = await queue.get()
        logger.info("Стартуем сценарий: %s / %s", task.email, task.session_id)

        await bot.send_message(
            task.chat_id,
            f"🚀 Сценарий стартовал для <code>{task.email}</code>…",
        )

        async def notify_2fa(email: str) -> None:
            """Колбэк для Playwright: сначала включаем приём кода, потом уведомляем админа."""
            set_pending_2fa(task.two_fa)
            await bot.send_message(
                runtime.admin_id,
                f"⚠️ Требуется код для <code>{email}</code>. Пришлите его в чат.",
            )

        try:
            result = await run_scenario(task, notify_2fa)
        except Exception as exc:
            logger.exception("Критическая ошибка вне сценария")
            await bot.send_message(runtime.admin_id, f"❌ Критическая ошибка: {exc}")
            queue.task_done()
            clear_pending_2fa()
            continue
        finally:
            clear_pending_2fa()

        if result.success:
            await bot.send_message(runtime.admin_id, _format_success(task, result))
        else:
            await bot.send_message(
                runtime.admin_id,
                f"❌ Сценарий упал для <code>{task.email}</code>:\n<pre>{result.error}</pre>",
            )
            if result.screenshot_path and result.screenshot_path.exists():
                await bot.send_photo(
                    runtime.admin_id,
                    photo=FSInputFile(result.screenshot_path),
                    caption=f"Скриншот ошибки ({task.session_id})",
                )

        queue.task_done()


async def main() -> None:
    bot = Bot(
        runtime.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())

    queue: asyncio.Queue[ScenarioTask] = asyncio.Queue()
    # aiogram 3 пробрасывает workflow_data как именованные аргументы в хендлеры.
    dp.workflow_data.update(queue=queue)
    dp.include_router(router)

    worker_task = asyncio.create_task(worker(queue, bot), name="scenario-worker")
    try:
        await dp.start_polling(bot)
    finally:
        worker_task.cancel()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
