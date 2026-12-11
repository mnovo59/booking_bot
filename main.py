"""Точка входа: python main.py"""
import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage, SimpleEventIsolation
from aiogram.types import BotCommand

from bot.handlers import build_router
from bot.handlers.common import on_error
from bot.middlewares.access import AccessMiddleware
from config import Settings
from database.db import create_engine, create_session_factory, init_db
from scheduler import create_scheduler
from services.booking import BookingService


def create_dispatcher(settings: Settings, service: BookingService) -> Dispatcher:
    # SimpleEventIsolation: апдейты одного пользователя обрабатываются по очереди.
    dp = Dispatcher(storage=MemoryStorage(), events_isolation=SimpleEventIsolation())
    dp["settings"] = settings
    dp["service"] = service
    access = AccessMiddleware(settings.admin_ids)
    dp.message.outer_middleware(access)
    dp.callback_query.outer_middleware(access)
    dp.include_router(build_router())
    dp.errors.register(on_error)
    return dp


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    settings = Settings()
    if not settings.admin_ids:
        logging.warning("ADMIN_IDS пуст — админ-панель будет недоступна.")

    engine = create_engine(settings.database_url)
    await init_db(engine)
    service = BookingService(create_session_factory(engine), settings)

    bot = Bot(
        settings.bot_token.get_secret_value(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = create_dispatcher(settings, service)
    scheduler = create_scheduler(bot, service)
    try:
        await bot.set_my_commands([
            BotCommand(command="start", description="Главное меню"),
            BotCommand(command="cancel", description="Отменить действие"),
        ])
        scheduler.start()
        await dp.start_polling(bot)
    finally:
        if scheduler.running:
            scheduler.shutdown(wait=False)
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
