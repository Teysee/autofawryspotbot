"""
Playwright-сценарий: logout-if-needed -> login by code -> 2FA -> выбор разового тарифа на 1 месяц
-> Fawry Pay + телефон -> извлечение Reference Code.

Сценарий не знает о Telegram. Связь с ботом — через два контракта:
- ScenarioTask  : что нужно сделать (+ TwoFARequest как канал ожидания кода);
- notify_2fa(email) : корутина из бота, которая шлёт сообщение админу и активирует приём кода.
"""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable, Optional

from playwright.async_api import (
    BrowserContext,
    Page,
    TimeoutError as PWTimeoutError,
    async_playwright,
)

from config import runtime

logger = logging.getLogger(__name__)

SCREENSHOT_DIR = Path(__file__).parent / "screenshots"
SCREENSHOT_DIR.mkdir(exist_ok=True)

# Reference Code: 11–12 цифр подряд, граничный класс \b чтобы не цеплять более длинные числа.
REFERENCE_CODE_PATTERN = re.compile(r"\b\d{11,12}\b")

Notify2FA = Callable[[str], Awaitable[None]]


@dataclass
class TwoFARequest:
    """Канал ожидания кода: воркер выставляет event, бот заполняет code."""

    event: asyncio.Event = field(default_factory=asyncio.Event)
    code: Optional[str] = None
    email: str = ""

    def submit(self, code: str) -> None:
        """Вызывается из обработчика бота, когда админ прислал код."""
        self.code = code
        self.event.set()


@dataclass
class ScenarioTask:
    """Контракт задачи, кладётся в asyncio.Queue из FSM-хендлера."""

    user_id: int
    chat_id: int
    platform: str
    session_id: str
    email: str
    two_fa: TwoFARequest = field(default_factory=TwoFARequest)


@dataclass
class ScenarioResult:
    """Результат сценария: либо reference_code, либо ошибка + (опц.) скриншот."""

    success: bool
    reference_code: Optional[str] = None
    error: Optional[str] = None
    screenshot_path: Optional[Path] = None


# ---------- private helpers ----------

async def _is_logged_in(page: Page) -> bool:
    """
    Считаем сессию активной, если за разумное время находим виджет аккаунта
    (он же триггер для меню logout). Если нет — считаем, что не залогинены.
    """
    try:
        await page.locator(
            "[data-test='user-menu'], [aria-label='Account menu']"
        ).first.wait_for(state="visible", timeout=2500)
        return True
    except PWTimeoutError:
        return False


async def _logout(page: Page) -> None:
    """Открыть пользовательское меню и нажать Logout/Sign out (EN или RU)."""
    try:
        await page.get_by_role(
            "button", name=re.compile(r"account|profile|menu|меню", re.I)
        ).first.click()
        await page.get_by_role(
            "menuitem", name=re.compile(r"log\s*out|sign\s*out|выход", re.I)
        ).click()
        await page.wait_for_load_state("networkidle")
    except PWTimeoutError:
        # Не критично: если меню недоступно — продолжаем как «уже разлогинены».
        logger.warning("Штатный logout не удался, продолжаем")


async def _login_by_code(
    page: Page, email: str, two_fa: TwoFARequest, notify_2fa: Notify2FA
) -> None:
    """
    Авторизация через одноразовый код:
    1) открываем форму логина и выбираем «Войти по коду»;
    2) вводим email и отправляем запрос на код;
    3) на появлении поля кода вызываем notify_2fa и ждём event;
    4) подставляем код и подтверждаем.
    """
    await page.get_by_role(
        "button", name=re.compile(r"log\s*in|sign\s*in|войти", re.I)
    ).first.click()

    await page.get_by_role(
        "button", name=re.compile(r"(log|sign).*code|войти.*код", re.I)
    ).click()

    await page.get_by_label(re.compile(r"e[-\s]?mail", re.I)).fill(email)
    await page.get_by_role(
        "button", name=re.compile(r"continue|send|next|продолжить|отправить", re.I)
    ).click()

    # Ждём поле кода — это сигнал, что 2FA нужно.
    code_input = page.get_by_label(re.compile(r"code|otp|verification|код", re.I))
    await code_input.wait_for(state="visible", timeout=15_000)

    two_fa.email = email
    await notify_2fa(email)
    await two_fa.event.wait()
    assert two_fa.code is not None, "2FA event set без кода"

    await code_input.fill(two_fa.code)
    await page.get_by_role(
        "button", name=re.compile(r"confirm|verify|submit|подтвердить", re.I)
    ).click()
    await page.wait_for_load_state("networkidle")


async def _select_one_time_plan(page: Page) -> None:
    """
    Переход к тарифам и выбор строго одноразового платежа на 1 месяц.
    Рекуррентные и иные периоды игнорируются за счёт явных фильтров.
    """
    await page.get_by_role(
        "link", name=re.compile(r"plans|pricing|subscription|тариф", re.I)
    ).first.click()

    # Переключатель типа платежа: One-time payment
    await page.get_by_role(
        "tab", name=re.compile(r"one[-\s]?time|разов", re.I)
    ).click()

    # Период: ровно 1 месяц. Сначала пробуем data-атрибут, затем — текст.
    one_month = (
        page.locator("[data-period='1-month'], [data-duration='1m']")
        .or_(page.get_by_text(re.compile(r"^\s*1\s+month\s*$", re.I)))
        .first
    )
    await one_month.click()

    await page.get_by_role(
        "button", name=re.compile(r"continue|next|proceed|продолжить", re.I)
    ).click()


async def _pay_via_fawry(page: Page, phone: str) -> None:
    """Выбрать Fawry Pay, ввести телефон, продолжить к экрану подтверждения."""
    await page.get_by_text(re.compile(r"fawry", re.I)).first.click()

    await page.get_by_label(
        re.compile(r"phone|mobile|номер|телефон", re.I)
    ).fill(phone)

    await page.get_by_role(
        "button", name=re.compile(r"continue|pay|proceed|оплатить", re.I)
    ).click()


async def _extract_reference_code(page: Page) -> str:
    """
    Ищем 11- или 12-значный код на странице подтверждения.
    Сначала ждём появления подходящего текста, затем выдёргиваем число регуляркой.
    """
    locator = page.get_by_text(REFERENCE_CODE_PATTERN).first
    await locator.wait_for(state="visible", timeout=60_000)

    text = await locator.inner_text()
    match = REFERENCE_CODE_PATTERN.search(text)
    if not match:
        raise ValueError(f"Reference Code не найден в тексте: {text!r}")
    return match.group(0)


async def _safe_screenshot(page: Page, name: str) -> Optional[Path]:
    """Защищённый скриншот: возвращает None, если страница уже не отвечает."""
    path = SCREENSHOT_DIR / f"{name}.png"
    try:
        await page.screenshot(path=str(path), full_page=True)
        return path
    except Exception as exc:
        logger.error("Не удалось сохранить скриншот: %s", exc)
        return None


# ---------- public entrypoint ----------

async def run_scenario(task: ScenarioTask, notify_2fa: Notify2FA) -> ScenarioResult:
    """
    Главная корутина. Один вызов = одна сессия браузера, гарантированно закрытая.
    Любая ошибка -> скриншот + ScenarioResult(success=False).
    """
    async with async_playwright() as pw:
        launch_kwargs: dict = {"headless": runtime.headless}
        if runtime.browser_path:
            launch_kwargs["executable_path"] = runtime.browser_path

        browser = await pw.chromium.launch(**launch_kwargs)
        context: BrowserContext = await browser.new_context()
        page = await context.new_page()

        try:
            await page.goto(runtime.target_url, wait_until="domcontentloaded")

            if await _is_logged_in(page):
                logger.info("Активная сессия найдена — выполняем logout")
                await _logout(page)

            await _login_by_code(page, task.email, task.two_fa, notify_2fa)
            await _select_one_time_plan(page)
            await _pay_via_fawry(page, runtime.phone)
            ref_code = await _extract_reference_code(page)

            return ScenarioResult(success=True, reference_code=ref_code)

        except PWTimeoutError as exc:
            shot = await _safe_screenshot(page, f"timeout_{task.session_id}")
            return ScenarioResult(
                success=False, error=f"TimeoutError: {exc}", screenshot_path=shot
            )

        except Exception as exc:
            logger.exception("Сценарий упал с неожиданной ошибкой")
            shot = await _safe_screenshot(page, f"error_{task.session_id}")
            return ScenarioResult(success=False, error=str(exc), screenshot_path=shot)

        finally:
            await context.close()
            await browser.close()
