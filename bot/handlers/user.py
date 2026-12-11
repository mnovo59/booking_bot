"""Действия гостя: начать бронирование, контакт, «Мои брони», отмена брони."""
from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove

from bot import texts
from bot.handlers.booking_flow import ask_confirm, start_booking
from bot.keyboards import user as kb
from bot.keyboards.callbacks import Menu, My
from bot.keyboards.common import main_menu
from bot.states import Booking
from bot.utils import notify_admins, show
from config import Settings
from services import rules
from services.booking import BookingError, BookingService

router = Router(name="user")


@router.callback_query(Menu.filter(F.action == "book"))
async def book(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await start_booking(callback, state)


@router.message(Booking.phone, F.contact)
async def contact(message: Message, state: FSMContext, service: BookingService):
    if message.contact.user_id != message.from_user.id:
        await message.answer(
            "⚠️ Отправьте <b>свой</b> контакт кнопкой ниже.", reply_markup=kb.contact_kb()
        )
        return
    phone = rules.normalize_phone(message.contact.phone_number)
    if phone is None:
        await message.answer("⚠️ Не удалось прочитать номер.", reply_markup=kb.contact_kb())
        return
    await state.update_data(
        phone=phone, name=message.from_user.full_name[:100]
    )
    await message.answer("👍 Номер получен.", reply_markup=ReplyKeyboardRemove())
    await ask_confirm(message, state, service)


@router.message(Booking.phone)
async def contact_required(message: Message):
    await message.answer(
        "📱 Номер нужно отправить кнопкой «Отправить контакт».", reply_markup=kb.contact_kb()
    )


async def show_my_bookings(callback: CallbackQuery, service: BookingService, is_admin: bool):
    items = await service.list_active(user_id=callback.from_user.id)
    if not items:
        await show(callback, "📭 У вас нет активных броней.", main_menu(is_admin))
        return
    body = "\n\n".join(texts.booking_details(service, r) for r in items)
    await show(
        callback, f"📖 <b>Ваши брони</b>\n\n{body}",
        kb.my_bookings_kb([(r, texts.short_label(service, r)) for r in items]),
    )


@router.callback_query(Menu.filter(F.action == "my"))
async def my_bookings(
    callback: CallbackQuery, state: FSMContext, service: BookingService, is_admin: bool
):
    await callback.answer()
    await state.clear()
    await show_my_bookings(callback, service, is_admin)


@router.callback_query(My.filter(F.action == "ask"))
async def ask_cancel(callback: CallbackQuery, callback_data: My):
    await callback.answer()
    await show(callback, "❓ Точно отменить бронь?", kb.cancel_booking_kb(callback_data.res_id))


@router.callback_query(My.filter(F.action == "drop"))
async def drop_booking(
    callback: CallbackQuery, callback_data: My, service: BookingService, settings: Settings,
    bot: Bot, is_admin: bool,
):
    try:
        res = await service.cancel(callback_data.res_id, callback.from_user.id)
    except BookingError as error:
        await callback.answer(str(error), show_alert=True)
        await show_my_bookings(callback, service, is_admin)
        return
    await callback.answer("Бронь отменена")
    await show(callback, "🗑 Бронь отменена.", main_menu(is_admin))
    await notify_admins(
        bot, settings.admin_ids, "🚫 <b>Гость отменил бронь</b>\n\n" + texts.admin_card(service, res)
    )
