"""/start, отмена, план зала, запасные обработчики и ошибки."""
import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery, ErrorEvent, FSInputFile, Message, ReplyKeyboardRemove,
)

from bot.keyboards.callbacks import Menu
from bot.keyboards.common import CANCEL_TEXT, cancel_kb, main_menu
from bot.states import Booking
from bot.utils import safe_send, show
from config import Settings

logger = logging.getLogger(__name__)
router = Router(name="common")
fallback = Router(name="fallback")

MENU_TEXT = "👋 Добро пожаловать!\nЗдесь можно забронировать столик. Выберите действие:"


async def drop_state(event: Message | CallbackQuery, state: FSMContext) -> None:
    """Сбрасывает диалог и убирает кнопку «Отправить контакт», если она была."""
    if await state.get_state() == Booking.phone.state:
        await event.bot.send_message(
            event.from_user.id, "Ввод номера отменён.", reply_markup=ReplyKeyboardRemove()
        )
    await state.clear()


@router.message(CommandStart())
async def start(message: Message, state: FSMContext, is_admin: bool):
    await drop_state(message, state)
    await message.answer(MENU_TEXT, reply_markup=main_menu(is_admin))


@router.message(Command("cancel"))
@router.message(F.text == CANCEL_TEXT)
async def cancel_message(message: Message, state: FSMContext, is_admin: bool):
    await drop_state(message, state)
    await message.answer("❌ Действие отменено.\n\n" + MENU_TEXT, reply_markup=main_menu(is_admin))


@router.callback_query(Menu.filter(F.action == "cancel"))
async def cancel_callback(callback: CallbackQuery, state: FSMContext, is_admin: bool):
    await callback.answer("Отменено")
    await drop_state(callback, state)
    await show(callback, "❌ Действие отменено.\n\n" + MENU_TEXT, main_menu(is_admin))


@router.callback_query(Menu.filter(F.action == "home"))
async def home(callback: CallbackQuery, state: FSMContext, is_admin: bool):
    await callback.answer()
    await drop_state(callback, state)
    await show(callback, MENU_TEXT, main_menu(is_admin))


@router.callback_query(Menu.filter(F.action == "plan"))
async def plan(callback: CallbackQuery, bot: Bot, settings: Settings):
    await callback.answer()
    if not settings.plan_path.is_file():
        await bot.send_message(callback.from_user.id, "🗺 План зала пока не загружен.")
        return
    await bot.send_photo(
        callback.from_user.id, FSInputFile(settings.plan_path), caption="🗺 План зала"
    )


@fallback.callback_query()
async def stale_button(callback: CallbackQuery):
    await callback.answer("Эта кнопка устарела. Нажмите /start", show_alert=True)


@fallback.message()
async def unknown_message(message: Message, state: FSMContext, is_admin: bool):
    if await state.get_state() is None:
        await message.answer("🤔 Не понял вас.\n\n" + MENU_TEXT, reply_markup=main_menu(is_admin))
    else:
        await message.answer(
            "👆 Пожалуйста, воспользуйтесь кнопками или отмените действие.",
            reply_markup=cancel_kb(),
        )


async def on_error(event: ErrorEvent, bot: Bot):
    logger.exception("Ошибка при обработке апдейта", exc_info=event.exception)
    source = event.update.callback_query or event.update.message
    if source and source.from_user:
        await safe_send(
            bot, source.from_user.id, "⚠️ Что-то пошло не так. Попробуйте ещё раз: /start"
        )
