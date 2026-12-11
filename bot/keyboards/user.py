from datetime import date, timedelta

from aiogram.types import InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.keyboards.callbacks import Menu, My, Pick
from bot.keyboards.common import CANCEL_TEXT, with_cancel
from database.models import Reservation, Table
from services import rules


def guests_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for n in range(1, rules.MAX_GUESTS + 1):
        kb.button(text=str(n), callback_data=Pick(field="guests", value=str(n)))
    kb.adjust(3)
    return with_cancel(kb)


def duration_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for minutes in (60, 90, 120, 180, 240, 300):
        kb.button(
            text=rules.format_duration(minutes),
            callback_data=Pick(field="duration", value=str(minutes)),
        )
    kb.button(text="✏️ Своё время", callback_data=Pick(field="duration", value="custom"))
    kb.adjust(3, 3, 1)
    return with_cancel(kb)


def date_kb(today: date) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="Сегодня", callback_data=Pick(field="date", value=today.isoformat()))
    tomorrow = today + timedelta(days=1)
    kb.button(text="Завтра", callback_data=Pick(field="date", value=tomorrow.isoformat()))
    kb.button(text="📅 Выбрать дату", callback_data=Pick(field="date", value="pick"))
    kb.adjust(2, 1)
    return with_cancel(kb)


def calendar_kb(today: date) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for day in rules.date_options(today):
        kb.button(
            text=rules.format_date(day),
            callback_data=Pick(field="date", value=day.isoformat()),
        )
    kb.adjust(2)
    return with_cancel(kb)


def hours_kb(hours: list[int]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for hour in hours:
        kb.button(text=f"{hour:02d}:00", callback_data=Pick(field="hour", value=str(hour)))
    kb.adjust(4)
    return with_cancel(kb)


def tables_kb(tables: list[Table]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for table in tables:
        icon = "👑" if table.is_vip else "🪑"
        kb.button(
            text=f"{icon} {table.title} · до {table.capacity} чел.",
            callback_data=Pick(field="table", value=str(table.id)),
        )
    kb.adjust(1)
    return with_cancel(kb)


def contact_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📱 Отправить контакт", request_contact=True)],
            [KeyboardButton(text=CANCEL_TEXT)],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def confirm_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Подтвердить", callback_data=Pick(field="confirm", value="yes"))
    return with_cancel(kb)


def my_bookings_kb(items: list[tuple[Reservation, str]]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for res, label in items:
        kb.button(text=f"🗑 Отменить: {label}", callback_data=My(action="ask", res_id=res.id))
    kb.button(text="⬅️ В меню", callback_data=Menu(action="home"))
    kb.adjust(1)
    return kb.as_markup()


def cancel_booking_kb(res_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="Да, отменить бронь", callback_data=My(action="drop", res_id=res_id))
    kb.button(text="⬅️ Оставить", callback_data=Menu(action="my"))
    kb.adjust(1)
    return kb.as_markup()
