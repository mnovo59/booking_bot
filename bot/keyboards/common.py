from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.keyboards.callbacks import Menu

CANCEL_TEXT = "❌ Отмена"


def with_cancel(builder: InlineKeyboardBuilder) -> InlineKeyboardMarkup:
    """Добавляет кнопку «Отмена» отдельной строкой."""
    extra = InlineKeyboardBuilder()
    extra.button(text=CANCEL_TEXT, callback_data=Menu(action="cancel"))
    builder.attach(extra)
    return builder.as_markup()


def cancel_kb() -> InlineKeyboardMarkup:
    return with_cancel(InlineKeyboardBuilder())


def main_menu(is_admin: bool) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🍽 Забронировать столик", callback_data=Menu(action="book"))
    kb.button(text="📖 Мои брони", callback_data=Menu(action="my"))
    kb.button(text="🗺 План зала", callback_data=Menu(action="plan"))
    if is_admin:
        kb.button(text="⚙️ Админ-панель", callback_data=Menu(action="admin"))
    kb.adjust(1)
    return kb.as_markup()
