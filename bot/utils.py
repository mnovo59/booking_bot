import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import CallbackQuery, Message

logger = logging.getLogger(__name__)


async def show(event: Message | CallbackQuery, text: str, reply_markup=None) -> None:
    """Для нажатия кнопки редактирует сообщение, иначе отправляет новое."""
    if isinstance(event, Message):
        await event.answer(text, reply_markup=reply_markup)
        return
    if isinstance(event.message, Message) and event.message.text is not None:
        try:
            await event.message.edit_text(text, reply_markup=reply_markup)
            return
        except TelegramBadRequest as error:
            if "message is not modified" in error.message:
                return
    await event.bot.send_message(event.from_user.id, text, reply_markup=reply_markup)


async def safe_send(bot: Bot, chat_id: int, text: str) -> bool:
    try:
        await bot.send_message(chat_id, text)
        return True
    except TelegramAPIError as error:
        logger.warning("Не удалось отправить сообщение %s: %s", chat_id, error)
        return False


async def notify_admins(bot: Bot, admin_ids: list[int], text: str) -> None:
    for admin_id in admin_ids:
        await safe_send(bot, admin_id, text)
