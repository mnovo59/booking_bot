from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.keyboards.callbacks import Adm, Menu, Pick
from bot.keyboards.common import with_cancel
from database.models import Table

PAGE_SIZE = 8


def panel_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="📋 Активные брони", callback_data=Adm(action="list"))
    kb.button(text="➕ Создать бронь", callback_data=Adm(action="new"))
    kb.button(text="🔒 Закрыть стол", callback_data=Adm(action="close"))
    kb.button(text="🔓 Открыть стол", callback_data=Adm(action="opened"))
    kb.button(text="📊 Статистика за день", callback_data=Adm(action="stats", id=1))
    kb.button(text="📈 Статистика за неделю", callback_data=Adm(action="stats", id=7))
    kb.button(text="⬅️ В меню", callback_data=Menu(action="home"))
    kb.adjust(2, 2, 2, 1)
    return kb.as_markup()


def back_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Админ-панель", callback_data=Menu(action="admin"))
    return kb.as_markup()


def reservations_kb(items: list[tuple[int, str]], page: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for res_id, label in items[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]:
        kb.button(text=label, callback_data=Adm(action="card", id=res_id))
    kb.adjust(1)
    nav = InlineKeyboardBuilder()
    if page > 0:
        nav.button(text="◀️", callback_data=Adm(action="list", id=page - 1))
    if (page + 1) * PAGE_SIZE < len(items):
        nav.button(text="▶️", callback_data=Adm(action="list", id=page + 1))
    nav.button(text="⬅️ Админ-панель", callback_data=Menu(action="admin"))
    nav.adjust(2)
    kb.attach(nav)
    return kb.as_markup()


def card_kb(res_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Стол освободился", callback_data=Adm(action="ask_free", id=res_id))
    kb.button(text="✏️ Редактировать", callback_data=Adm(action="edit", id=res_id))
    kb.button(text="⬅️ К списку", callback_data=Adm(action="list"))
    kb.adjust(1)
    return kb.as_markup()


def confirm_free_kb(res_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="Да, освободить", callback_data=Adm(action="free", id=res_id))
    kb.button(text="⬅️ Назад", callback_data=Adm(action="card", id=res_id))
    kb.adjust(1)
    return kb.as_markup()


def edit_kb(res_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for text, action in (
        ("👥 Гости", "e_guests"), ("⏱ Длительность", "e_duration"),
        ("📅 Дата и время", "e_date"), ("🪑 Стол", "e_table"),
        ("👤 Имя", "e_name"), ("📞 Телефон", "e_phone"),
    ):
        kb.button(text=text, callback_data=Adm(action=action, id=res_id))
    kb.button(text="⬅️ К брони", callback_data=Adm(action="card", id=res_id))
    kb.adjust(2, 2, 2, 1)
    return kb.as_markup()


def pick_table_kb(tables: list[Table]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for table in tables:
        mark = " 🔒" if table.is_closed else ""
        kb.button(text=table.title + mark, callback_data=Pick(field="table", value=str(table.id)))
    kb.adjust(2)
    return with_cancel(kb)


def closed_tables_kb(tables: list[Table]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for table in tables:
        kb.button(text=f"🔓 {table.title}", callback_data=Adm(action="open", id=table.id))
    kb.button(text="⬅️ Админ-панель", callback_data=Menu(action="admin"))
    kb.adjust(1)
    return kb.as_markup()


def close_start_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="⚡ Прямо сейчас", callback_data=Pick(field="from", value="now"))
    return with_cancel(kb)


def close_end_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for hours in (1, 2, 4, 8, 24):
        kb.button(text=f"{hours} ч", callback_data=Pick(field="for", value=str(hours)))
    kb.adjust(5)
    return with_cancel(kb)
