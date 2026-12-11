from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject


class AccessMiddleware(BaseMiddleware):
    """Работает только в личных чатах и отмечает администраторов (data['is_admin'])."""

    def __init__(self, admin_ids: list[int]):
        self.admin_ids = frozenset(admin_ids)

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        chat = data.get("event_chat")
        if chat is not None and chat.type != "private":
            if isinstance(event, CallbackQuery):
                await event.answer("Бот работает только в личных сообщениях", show_alert=True)
            elif isinstance(event, Message) and (event.text or "").startswith("/start"):
                await event.answer("👋 Напишите мне в личные сообщения, чтобы забронировать стол.")
            return None
        user = data.get("event_from_user")
        data["is_admin"] = user is not None and user.id in self.admin_ids
        return await handler(event, data)
