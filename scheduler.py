"""Фоновые задачи: напоминания, завершение броней, открытие столов."""
import logging
from datetime import datetime

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from bot import texts
from bot.utils import safe_send
from services.booking import BookingService

logger = logging.getLogger(__name__)


async def send_reminders(bot: Bot, service: BookingService) -> None:
    for res in await service.due_reminders():
        sent = await safe_send(
            bot, res.user_id,
            "⏰ <b>Напоминание!</b> Ваша бронь начнётся меньше чем через 30 минут.\n\n"
            + texts.booking_details(service, res),
        )
        # Если отправить не вышло, попробуем снова на следующем запуске.
        if sent:
            await service.mark_reminded(res.id)


def create_scheduler(bot: Bot, service: BookingService) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=service.settings.tz)
    common = {"coalesce": True, "max_instances": 1, "misfire_grace_time": 60}
    # Первый запуск сразу при старте: наверстываем то, что накопилось, пока бот был выключен.
    now = datetime.now(service.settings.tz)
    scheduler.add_job(
        service.maintenance, "interval", minutes=1, next_run_time=now, **common
    )
    scheduler.add_job(
        send_reminders, "interval", seconds=30, args=(bot, service), next_run_time=now, **common
    )
    return scheduler
