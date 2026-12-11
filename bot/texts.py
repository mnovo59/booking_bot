"""Форматирование сообщений."""
from html import escape

from database.models import Reservation
from services import rules
from services.booking import BookingService


def period(service: BookingService, res: Reservation) -> str:
    start, end = service.to_local(res.start_time), service.to_local(res.end_time)
    return f"{start:%H:%M}–{end:%H:%M}"


def short_label(service: BookingService, res: Reservation) -> str:
    start = service.to_local(res.start_time)
    return f"{res.table.title} · {start:%d.%m %H:%M}"


def booking_details(service: BookingService, res: Reservation) -> str:
    start = service.to_local(res.start_time)
    return (
        f"🪑 <b>{res.table.title}</b>\n"
        f"📅 Дата: <b>{rules.format_date(start)}</b>\n"
        f"🕐 Время: <b>{period(service, res)}</b>\n"
        f"⏱ Продолжительность: <b>{rules.format_duration(res.duration_minutes)}</b>\n"
        f"👥 Гостей: <b>{res.guests_count}</b>"
    )


def admin_card(service: BookingService, res: Reservation) -> str:
    source = "через бота" if res.user_id else "по звонку"
    end = service.to_local(res.end_time)
    busy = f"\n\n🔴 Стол занят до <b>{end:%d.%m %H:%M}</b>" if res.status == "active" else ""
    return (
        f"<b>Бронь №{res.id}</b> ({source})\n\n"
        f"{booking_details(service, res)}\n"
        f"👤 {escape(res.user_name)}\n"
        f"📞 {escape(res.phone)}{busy}"
    )
