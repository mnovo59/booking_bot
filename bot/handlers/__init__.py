from aiogram import Router

from bot.handlers import admin, booking_flow, common, user


def build_router() -> Router:
    root = Router()
    # Порядок важен: «Отмена» перехватывается первой, «устаревшие кнопки» — последними.
    root.include_routers(
        common.router, admin.router, booking_flow.router, user.router, common.fallback
    )
    return root
