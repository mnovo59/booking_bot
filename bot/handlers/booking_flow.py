"""Шаги бронирования, общие для гостя и администратора."""
from datetime import date
from html import escape

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.keyboards import user as kb
from bot.keyboards.callbacks import Pick
from bot.keyboards.common import cancel_kb, main_menu
from bot.states import AdminBooking, Booking
from bot.utils import notify_admins, show
from config import Settings
from services import rules
from services.booking import BookingError, BookingService

router = Router(name="booking_flow")


async def start_booking(
    callback: CallbackQuery, state: FSMContext, *, by_admin: bool = False
) -> None:
    await state.clear()
    await state.update_data(by_admin=by_admin)
    await state.set_state(Booking.guests)
    await show(callback, "👥 Сколько будет гостей?", kb.guests_kb())


# ---------- гости ----------

async def accept_guests(event: Message | CallbackQuery, state: FSMContext, raw: str) -> None:
    guests = rules.parse_guests(raw)
    if guests is None:
        await show(event, f"⚠️ Введите число от 1 до {rules.MAX_GUESTS}.", kb.guests_kb())
        return
    await state.update_data(guests=guests)
    await state.set_state(Booking.duration)
    note = "👑 Для такой компании доступен только VIP-стол.\n\n" \
        if guests >= rules.VIP_ONLY_FROM else ""
    await show(event, note + "⏱ На сколько бронируем?", kb.duration_kb())


@router.callback_query(Booking.guests, Pick.filter(F.field == "guests"))
async def guests_button(callback: CallbackQuery, callback_data: Pick, state: FSMContext):
    await callback.answer()
    await accept_guests(callback, state, callback_data.value)


@router.message(Booking.guests, F.text)
async def guests_text(message: Message, state: FSMContext):
    await accept_guests(message, state, message.text)


# ---------- длительность ----------

async def ask_date(
    event: Message | CallbackQuery, state: FSMContext, service: BookingService
) -> None:
    await state.set_state(Booking.date)
    await show(event, "📅 На какой день?", kb.date_kb(service.today()))


@router.callback_query(Booking.duration, Pick.filter(F.field == "duration"))
async def duration_button(
    callback: CallbackQuery, callback_data: Pick, state: FSMContext, service: BookingService
):
    await callback.answer()
    if callback_data.value == "custom":
        await state.set_state(Booking.custom_duration)
        await show(
            callback, "✏️ Введите длительность в часах от 1 до 5, например <b>2,5</b>:",
            cancel_kb(),
        )
        return
    await state.update_data(duration=int(callback_data.value))
    await ask_date(callback, state, service)


@router.message(Booking.custom_duration, F.text)
async def duration_text(message: Message, state: FSMContext, service: BookingService):
    minutes = rules.parse_duration(message.text)
    if minutes is None:
        await message.answer(
            "⚠️ Нужно число от 1 до 5 (шаг 15 минут), например 1,5 или 3.",
            reply_markup=cancel_kb(),
        )
        return
    await state.update_data(duration=minutes)
    await ask_date(message, state, service)


# ---------- дата и время ----------

@router.callback_query(Booking.date, Pick.filter(F.field == "date"))
async def date_button(
    callback: CallbackQuery, callback_data: Pick, state: FSMContext, service: BookingService
):
    await callback.answer()
    today = service.today()
    if callback_data.value == "pick":
        await show(callback, "📅 Выберите дату:", kb.calendar_kb(today))
        return
    day = date.fromisoformat(callback_data.value)
    if day not in rules.date_options(today):
        await show(callback, "⚠️ Эта дата уже недоступна. Выберите другую:", kb.calendar_kb(today))
        return
    data = await state.get_data()
    hours = await service.available_hours(day, data["duration"], data["guests"])
    if not hours:
        await show(
            callback,
            f"😔 На {rules.format_date(day)} свободных столов нет. Выберите другую дату:",
            kb.calendar_kb(today),
        )
        return
    await state.update_data(date=day.isoformat())
    await state.set_state(Booking.time)
    await show(callback, f"🕐 {rules.format_date(day)}. Во сколько начать?", kb.hours_kb(hours))


@router.callback_query(Booking.time, Pick.filter(F.field == "hour"))
async def hour_button(
    callback: CallbackQuery, callback_data: Pick, state: FSMContext, service: BookingService
):
    await callback.answer()
    data = await state.get_data()
    day, hour = date.fromisoformat(data["date"]), int(callback_data.value)
    hours = await service.available_hours(day, data["duration"], data["guests"])
    if hour not in hours:
        await state.set_state(Booking.date)
        await show(
            callback, "😔 Это время уже недоступно. Выберите дату заново:",
            kb.date_kb(service.today()),
        )
        return
    tables = await service.free_tables(
        service.to_utc(day, hour), data["duration"], data["guests"]
    )
    await state.update_data(hour=hour)
    await state.set_state(Booking.table)
    await show(callback, "🪑 Свободные столы — выберите:", kb.tables_kb(tables))


# ---------- стол ----------

@router.callback_query(Booking.table, Pick.filter(F.field == "table"))
async def table_button(
    callback: CallbackQuery, callback_data: Pick, state: FSMContext, service: BookingService,
    bot: Bot,
):
    await callback.answer()
    data = await state.get_data()
    start = service.to_utc(date.fromisoformat(data["date"]), data["hour"])
    tables = await service.free_tables(start, data["duration"], data["guests"])
    table = next((t for t in tables if t.id == int(callback_data.value)), None)
    if table is None:
        await show(callback, "😔 Стол только что заняли. Выберите другой:", kb.tables_kb(tables))
        return
    await state.update_data(table_id=table.id, table_title=table.title)

    if data["by_admin"]:
        await state.set_state(AdminBooking.name)
        await show(callback, "👤 Введите имя гостя:", cancel_kb())
        return
    await state.set_state(Booking.phone)
    await show(callback, f"✅ Выбран: <b>{table.title}</b>")
    await bot.send_message(
        callback.from_user.id,
        "📱 Нажмите кнопку «Отправить контакт», чтобы поделиться номером телефона.",
        reply_markup=kb.contact_kb(),
    )


# ---------- подтверждение ----------

async def ask_confirm(message: Message, state: FSMContext, service: BookingService) -> None:
    data = await state.get_data()
    day = date.fromisoformat(data["date"])
    start = service.to_local(service.to_utc(day, data["hour"]))
    await state.set_state(Booking.confirm)
    await message.answer(
        "📝 <b>Проверьте бронь</b>\n\n"
        f"🪑 {data['table_title']}\n"
        f"📅 {rules.format_date(start)} в {start:%H:%M}\n"
        f"⏱ {rules.format_duration(data['duration'])}\n"
        f"👥 Гостей: {data['guests']}\n"
        f"👤 {escape(data['name'])}\n"
        f"📞 {data['phone']}",
        reply_markup=kb.confirm_kb(),
    )


@router.callback_query(Booking.confirm, Pick.filter(F.field == "confirm"))
async def confirm(
    callback: CallbackQuery, state: FSMContext, service: BookingService, settings: Settings,
    bot: Bot, is_admin: bool,
):
    await callback.answer()
    data = await state.get_data()
    await state.clear()  # повторное нажатие не создаст вторую бронь
    by_admin = data["by_admin"] and is_admin
    try:
        res = await service.create(
            table_id=data["table_id"],
            user_id=None if by_admin else callback.from_user.id,
            user_name=data["name"],
            phone=data["phone"],
            guests=data["guests"],
            start=service.to_utc(date.fromisoformat(data["date"]), data["hour"]),
            duration=data["duration"],
        )
    except BookingError as error:
        await show(callback, f"{error}\n\nНачните бронирование заново.", main_menu(is_admin))
        return

    await show(
        callback,
        "🎉 <b>Столик забронирован!</b>\n\n"
        f"{texts.booking_details(service, res)}\n\n"
        + ("" if by_admin else "Ждём вас! 🥂"),
        main_menu(is_admin),
    )
    if not by_admin:
        await notify_admins(
            bot, settings.admin_ids,
            "🔔 <b>Новая бронь!</b>\n\n" + texts.admin_card(service, res),
        )
