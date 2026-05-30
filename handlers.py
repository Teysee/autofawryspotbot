"""
FSM-диалоги:
- сбор данных для сценария (платформа -> session_id -> email);
- настройки (путь к браузеру, телефон, headed/headless);
- приёмник 2FA-кода от админа (через модульное состояние _pending_2fa).

Доступ имеет только админ (ADMIN_ID). Все запросы от чужих игнорируются с вежливым отказом.
"""
from __future__ import annotations

import logging
from typing import Optional

from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from browser_bot import ScenarioTask, TwoFARequest
from config import runtime

logger = logging.getLogger(__name__)
router = Router()

# Список платформ для выбора кнопками. Пока — одна (Spotify); при необходимости добавь сюда новые.
PLATFORMS = ["Spotify"]

# Модульно-глобальный «канал» 2FA. Единственный воркер => одно ожидание за раз.
_pending_2fa: Optional[TwoFARequest] = None


def set_pending_2fa(req: TwoFARequest) -> None:
    """Вызывается воркером перед уведомлением админа о необходимости кода."""
    global _pending_2fa
    _pending_2fa = req


def clear_pending_2fa() -> None:
    """Вызывается воркером после завершения/падения сценария на всякий случай."""
    global _pending_2fa
    _pending_2fa = None


# ---------- FSM ----------

class ScenarioFSM(StatesGroup):
    waiting_platform = State()
    waiting_session_id = State()
    waiting_email = State()


class SettingsFSM(StatesGroup):
    waiting_browser_path = State()
    waiting_phone = State()


# ---------- клавиатуры ----------

def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🎯 Запустить сценарий", callback_data="start_scenario")],
            [InlineKeyboardButton(text="⚙️ Настройки", callback_data="open_settings")],
        ]
    )


def platforms_menu() -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=p, callback_data=f"platform:{p}")] for p in PLATFORMS]
    rows.append([InlineKeyboardButton(text="⬅️ Отмена", callback_data="cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def settings_menu() -> InlineKeyboardMarkup:
    mode = "headless" if runtime.headless else "headed"
    browser = runtime.browser_path or "system"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"🌐 Браузер: {browser}", callback_data="set_browser")],
            [InlineKeyboardButton(text=f"📱 Телефон: {runtime.phone}", callback_data="set_phone")],
            [InlineKeyboardButton(text=f"🖥 Режим: {mode}", callback_data="toggle_headless")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="back_main")],
        ]
    )


# ---------- общие гейтуэи ----------

def _is_admin(user_id: int) -> bool:
    return user_id == runtime.admin_id


@router.message(CommandStart())
async def cmd_start(msg: Message) -> None:
    """Стартовое меню. Не-админ получает отказ."""
    if not _is_admin(msg.from_user.id):
        await msg.answer("⛔️ Доступ запрещён.")
        return
    await msg.answer("Главное меню:", reply_markup=main_menu())


@router.callback_query(F.data == "back_main")
async def cb_back_main(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await call.message.edit_text("Главное меню:", reply_markup=main_menu())
    await call.answer()


@router.callback_query(F.data == "cancel")
async def cb_cancel(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await call.message.edit_text("Отменено.", reply_markup=main_menu())
    await call.answer()


# ---------- сценарий: сбор данных ----------

@router.callback_query(F.data == "start_scenario")
async def cb_start_scenario(call: CallbackQuery, state: FSMContext) -> None:
    """Запуск FSM сбора данных."""
    await state.set_state(ScenarioFSM.waiting_platform)
    await call.message.edit_text("Выберите платформу:", reply_markup=platforms_menu())
    await call.answer()


@router.callback_query(ScenarioFSM.waiting_platform, F.data.startswith("platform:"))
async def cb_platform(call: CallbackQuery, state: FSMContext) -> None:
    platform = call.data.split(":", 1)[1]
    await state.update_data(platform=platform)
    await state.set_state(ScenarioFSM.waiting_session_id)
    await call.message.edit_text(
        f"Платформа: <b>{platform}</b>\nВведите ID сессии:", parse_mode="HTML"
    )
    await call.answer()


@router.message(ScenarioFSM.waiting_session_id)
async def msg_session_id(msg: Message, state: FSMContext) -> None:
    await state.update_data(session_id=msg.text.strip())
    await state.set_state(ScenarioFSM.waiting_email)
    await msg.answer("Введите email:")


@router.message(ScenarioFSM.waiting_email)
async def msg_email(msg: Message, state: FSMContext, queue) -> None:
    """Финальный шаг FSM: формируем ScenarioTask и кладём в очередь."""
    data = await state.update_data(email=msg.text.strip())
    await state.clear()

    task = ScenarioTask(
        user_id=msg.from_user.id,
        chat_id=msg.chat.id,
        platform=data["platform"],
        session_id=data["session_id"],
        email=data["email"],
    )
    await queue.put(task)

    await msg.answer(
        "✅ Задача добавлена в очередь.\n"
        f"<b>Платформа:</b> {task.platform}\n"
        f"<b>Session ID:</b> <code>{task.session_id}</code>\n"
        f"<b>Email:</b> {task.email}",
        parse_mode="HTML",
        reply_markup=main_menu(),
    )


# ---------- настройки ----------

@router.callback_query(F.data == "open_settings")
async def cb_open_settings(call: CallbackQuery) -> None:
    await call.message.edit_text(
        "⚙️ <b>Настройки</b>", parse_mode="HTML", reply_markup=settings_menu()
    )
    await call.answer()


@router.callback_query(F.data == "set_browser")
async def cb_set_browser(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(SettingsFSM.waiting_browser_path)
    await call.message.edit_text(
        "Пришлите путь к executable браузера "
        "(или <code>system</code> для встроенного):",
        parse_mode="HTML",
    )
    await call.answer()


@router.message(SettingsFSM.waiting_browser_path)
async def msg_browser_path(msg: Message, state: FSMContext) -> None:
    value = msg.text.strip()
    runtime.browser_path = "" if value.lower() == "system" else value
    await state.clear()
    await msg.answer("Путь обновлён.", reply_markup=settings_menu())


@router.callback_query(F.data == "set_phone")
async def cb_set_phone(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(SettingsFSM.waiting_phone)
    await call.message.edit_text("Пришлите номер телефона для Fawry:")
    await call.answer()


@router.message(SettingsFSM.waiting_phone)
async def msg_phone(msg: Message, state: FSMContext) -> None:
    runtime.phone = msg.text.strip()
    await state.clear()
    await msg.answer("Номер обновлён.", reply_markup=settings_menu())


@router.callback_query(F.data == "toggle_headless")
async def cb_toggle_headless(call: CallbackQuery) -> None:
    runtime.headless = not runtime.headless
    await call.message.edit_text(
        "⚙️ <b>Настройки</b>", parse_mode="HTML", reply_markup=settings_menu()
    )
    await call.answer("Режим переключён")


# ---------- приёмник 2FA-кода ----------

# Хендлер с фильтром: только если воркер ждёт код, и сообщение пришло от админа,
# и нет активного FSM (чтобы не перехватывать ввод session_id/email/настроек).
@router.message(
    F.from_user.id == runtime.admin_id,
    F.text.regexp(r"^\s*\d{3,10}\s*$"),
)
async def msg_two_fa_code(msg: Message, state: FSMContext) -> None:
    """Принимает код, только если в данный момент идёт ожидание 2FA и FSM пуст."""
    if _pending_2fa is None:
        return
    if await state.get_state() is not None:
        # Идёт другой диалог (например, ввод session_id) — пусть его и обработает.
        return
    _pending_2fa.submit(msg.text.strip())
    await msg.answer("🔑 Код принят, продолжаем сценарий…")
