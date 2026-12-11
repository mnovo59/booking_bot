"""Админ-панель. Все обработчики доступны только пользователям из ADMIN_IDS."""
from datetime import date, datetime, timedelta

from aiogram import Bot, F, Router
from aiogram.filters import Command, Filter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, TelegramObject

from bot import texts
from bot.handlers.booking_flow import ask_confirm, start_booking
from bot.keyboards import admin as akb
from bot.keyboards import user as ukb
from bot.keyboards.callbacks import Adm, Menu, Pick
from bot.keyboards.common import cancel_kb
from bot.states import AdminBooking, CloseTable, EditReservation
from bot.utils import safe_send, show
from services import rules
from services.booking import BookingError, BookingService


class IsAdmin(Filter):
    async def __call__(self, event: TelegramObject, is_admin: bool = False) -> bool:
        return is_admin


router = Router(name="admin")
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())

PANEL_TEXT = "⚙️ <b>Админ-панель</b>"
PHONE_ERROR = "⚠️ Некорректный номер. Пример: +7 999 123-45-67"
NAME_ERROR = "⚠️ Имя должно содержать от 2 до 100 символов."


@router.message(Command("admin"))
async def panel_command(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(PANEL_TEXT, reply_markup=akb.panel_kb())


@router.callback_query(Menu.filter(F.action == "admin"))
async def panel(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.clear()
    await show(callback, PANEL_TEXT, akb.panel_kb())


# ================= список и карточка брони =================

@router.callback_query(Adm.filter(F.action == "list"))
async def reservations(
    callback: CallbackQuery, callback_data: Adm, state: FSMContext, service: BookingService
):
    await callback.answer()
    await state.clear()
    items = await service.list_active()
    if not items:
        await show(callback, "📭 Активных броней нет.", akb.back_kb())
        return
    page = max(0, min(callback_data.id, (len(items) - 1) // akb.PAGE_SIZE))
    chunk = items[page * akb.PAGE_SIZE:(page + 1) * akb.PAGE_SIZE]
    lines = []
    for r in chunk:
        start, end = service.to_local(r.start_time), service.to_local(r.end_time)
        lines.append(
            f"• <b>{r.table.title}</b> — {start:%d.%m %H:%M}, занят до <b>{end:%H:%M}</b>"
        )
    buttons = [(r.id, texts.short_label(service, r)) for r in items]
    await show(
        callback,
        f"📋 <b>Активные брони: {len(items)}</b>\n\n" + "\n".join(lines),
        akb.reservations_kb(buttons, page),
    )


async def show_card(
    event: Message | CallbackQuery, service: BookingService, res_id: int, note: str = ""
) -> None:
    try:
        res = await service.get_active(res_id)
    except BookingError as error:
        await show(event, str(error), akb.back_kb())
        return
    await show(event, note + texts.admin_card(service, res), akb.card_kb(res_id))


@router.callback_query(Adm.filter(F.action == "card"))
async def card(
    callback: CallbackQuery, callback_data: Adm, state: FSMContext, service: BookingService
):
    await callback.answer()
    await state.clear()
    await show_card(callback, service, callback_data.id)


@router.callback_query(Adm.filter(F.action == "ask_free"))
async def ask_free(callback: CallbackQuery, callback_data: Adm):
    await callback.answer()
    await show(
        callback,
        "❓ Завершить бронь и освободить стол?\n(Ещё не начавшаяся бронь будет отменена.)",
        akb.confirm_free_kb(callback_data.id),
    )


@router.callback_query(Adm.filter(F.action == "free"))
async def free(
    callback: CallbackQuery, callback_data: Adm, service: BookingService, bot: Bot
):
    await callback.answer()
    try:
        res = await service.release(callback_data.id)
    except BookingError as error:
        await show(callback, str(error), akb.back_kb())
        return
    await show(callback, f"✅ {res.table.title} освобождён.", akb.back_kb())
    if res.user_id and res.status == "cancelled":
        await safe_send(
            bot, res.user_id,
            "ℹ️ Администратор отменил вашу бронь:\n\n" + texts.booking_details(service, res),
        )


# ================= ручное создание =================

@router.callback_query(Adm.filter(F.action == "new"))
async def new_booking(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await start_booking(callback, state, by_admin=True)


@router.message(AdminBooking.name, F.text)
async def new_name(message: Message, state: FSMContext):
    name = rules.clean_name(message.text)
    if name is None:
        await message.answer(NAME_ERROR, reply_markup=cancel_kb())
        return
    await state.update_data(name=name)
    await state.set_state(AdminBooking.phone)
    await message.answer("📞 Введите телефон гостя:", reply_markup=cancel_kb())


@router.message(AdminBooking.phone, F.text | F.contact)
async def new_phone(message: Message, state: FSMContext, service: BookingService):
    raw = message.contact.phone_number if message.contact else message.text
    phone = rules.normalize_phone(raw)
    if phone is None:
        await message.answer(PHONE_ERROR, reply_markup=cancel_kb())
        return
    await state.update_data(phone=phone)
    await ask_confirm(message, state, service)


# ================= редактирование =================

@router.callback_query(Adm.filter(F.action == "edit"))
async def edit_menu(callback: CallbackQuery, callback_data: Adm, state: FSMContext):
    await callback.answer()
    await state.clear()
    await show(callback, "✏️ Что изменить?", akb.edit_kb(callback_data.id))


@router.callback_query(Adm.filter(F.action.startswith("e_")))
async def edit_field(
    callback: CallbackQuery, callback_data: Adm, state: FSMContext, service: BookingService
):
    await callback.answer()
    res_id, field = callback_data.id, callback_data.action.removeprefix("e_")
    try:
        await service.get_active(res_id)
        tables = await service.tables_for_edit(res_id) if field == "table" else []
    except BookingError as error:
        await show(callback, str(error), akb.back_kb())
        return

    prompts = {
        "guests": ("👥 Новое число гостей:", ukb.guests_kb()),
        "duration": ("⏱ Новая длительность (кнопкой или числом часов):", ukb.duration_kb()),
        "date": ("📅 Новая дата:", ukb.calendar_kb(service.today())),
        "table": ("🪑 Свободные подходящие столы:", ukb.tables_kb(tables)),
        "name": ("👤 Новое имя гостя:", cancel_kb()),
        "phone": ("📞 Новый телефон:", cancel_kb()),
    }
    await state.set_state(getattr(EditReservation, field))
    await state.update_data(edit_id=res_id)
    await show(callback, *prompts[field])


async def apply_edit(
    event: Message | CallbackQuery, state: FSMContext, service: BookingService, bot: Bot,
    **changes,
) -> None:
    res_id = (await state.get_data())["edit_id"]
    try:
        res = await service.update(res_id, **changes)
    except BookingError as error:
        await state.clear()
        await show(event, str(error), akb.edit_kb(res_id))
        return
    await state.clear()
    await show_card(event, service, res_id, note="✅ Изменения сохранены.\n\n")
    if res.user_id and not {"user_name", "phone"} & changes.keys():
        await safe_send(
            bot, res.user_id,
            "✏️ Администратор изменил вашу бронь:\n\n" + texts.booking_details(service, res),
        )


@router.callback_query(EditReservation.guests, Pick.filter(F.field == "guests"))
async def edit_guests(
    callback: CallbackQuery, callback_data: Pick, state: FSMContext, service: BookingService,
    bot: Bot,
):
    await callback.answer()
    await apply_edit(callback, state, service, bot, guests=int(callback_data.value))


@router.callback_query(EditReservation.duration, Pick.filter(F.field == "duration"))
async def edit_duration(
    callback: CallbackQuery, callback_data: Pick, state: FSMContext, service: BookingService,
    bot: Bot,
):
    await callback.answer()
    if callback_data.value == "custom":
        await show(callback, "✏️ Введите часы, например 2,5:", cancel_kb())
        return
    await apply_edit(callback, state, service, bot, duration=int(callback_data.value))


@router.message(EditReservation.duration, F.text)
async def edit_duration_text(
    message: Message, state: FSMContext, service: BookingService, bot: Bot
):
    minutes = rules.parse_duration(message.text)
    if minutes is None:
        await message.answer("⚠️ Число от 1 до 5 с шагом 0,25.", reply_markup=cancel_kb())
        return
    await apply_edit(message, state, service, bot, duration=minutes)


@router.callback_query(EditReservation.date, Pick.filter(F.field == "date"))
async def edit_date(
    callback: CallbackQuery, callback_data: Pick, state: FSMContext, service: BookingService
):
    await callback.answer()
    data = await state.get_data()
    day = date.fromisoformat(callback_data.value)
    try:
        res = await service.get_active(data["edit_id"])
    except BookingError as error:
        await state.clear()
        await show(callback, str(error), akb.back_kb())
        return
    hours = await service.available_hours(
        day, res.duration_minutes, res.guests_count, exclude_id=res.id
    )
    if day not in rules.date_options(service.today()) or not hours:
        await show(
            callback, "😔 На эту дату мест нет. Выберите другую:",
            ukb.calendar_kb(service.today()),
        )
        return
    await state.update_data(date=day.isoformat())
    await state.set_state(EditReservation.time)
    await show(callback, "🕐 Новое время начала:", ukb.hours_kb(hours))


@router.callback_query(EditReservation.time, Pick.filter(F.field == "hour"))
async def edit_time(
    callback: CallbackQuery, callback_data: Pick, state: FSMContext, service: BookingService,
    bot: Bot,
):
    await callback.answer()
    day = date.fromisoformat((await state.get_data())["date"])
    start = service.to_utc(day, int(callback_data.value))
    await apply_edit(callback, state, service, bot, start=start)


@router.callback_query(EditReservation.table, Pick.filter(F.field == "table"))
async def edit_table(
    callback: CallbackQuery, callback_data: Pick, state: FSMContext, service: BookingService,
    bot: Bot,
):
    await callback.answer()
    await apply_edit(callback, state, service, bot, table_id=int(callback_data.value))


@router.message(EditReservation.name, F.text)
async def edit_name(message: Message, state: FSMContext, service: BookingService, bot: Bot):
    name = rules.clean_name(message.text)
    if name is None:
        await message.answer(NAME_ERROR, reply_markup=cancel_kb())
        return
    await apply_edit(message, state, service, bot, user_name=name)


@router.message(EditReservation.phone, F.text)
async def edit_phone(message: Message, state: FSMContext, service: BookingService, bot: Bot):
    phone = rules.normalize_phone(message.text)
    if phone is None:
        await message.answer(PHONE_ERROR, reply_markup=cancel_kb())
        return
    await apply_edit(message, state, service, bot, phone=phone)


# ================= закрытие и открытие столов =================

@router.callback_query(Adm.filter(F.action == "close"))
async def close_begin(callback: CallbackQuery, state: FSMContext, service: BookingService):
    await callback.answer()
    await state.clear()
    await state.set_state(CloseTable.table)
    await show(callback, "🔒 Какой стол закрыть?", akb.pick_table_kb(await service.list_tables()))


@router.callback_query(CloseTable.table, Pick.filter(F.field == "table"))
async def close_pick(callback: CallbackQuery, callback_data: Pick, state: FSMContext):
    await callback.answer()
    await state.update_data(table_id=int(callback_data.value))
    await state.set_state(CloseTable.start)
    await show(
        callback,
        "С какого момента закрыть?\nНажмите кнопку или введите <b>ДД.ММ ЧЧ:ММ</b>.",
        akb.close_start_kb(),
    )


def parse_moment(raw: str, service: BookingService):
    value = rules.parse_datetime(raw, service.today())
    return None if value is None else service.to_utc(value.date(), value.hour, value.minute)


async def ask_close_end(event: Message | CallbackQuery, state: FSMContext, start) -> None:
    await state.update_data(start=start.isoformat())
    await state.set_state(CloseTable.end)
    await show(
        event,
        "На сколько закрыть?\nНажмите кнопку или введите окончание <b>ДД.ММ ЧЧ:ММ</b>.",
        akb.close_end_kb(),
    )


@router.callback_query(CloseTable.start, Pick.filter(F.field == "from"))
async def close_now(callback: CallbackQuery, state: FSMContext, service: BookingService):
    await callback.answer()
    await ask_close_end(callback, state, service.now())


@router.message(CloseTable.start, F.text)
async def close_start_text(message: Message, state: FSMContext, service: BookingService):
    start = parse_moment(message.text, service)
    if start is None:
        await message.answer(
            "⚠️ Формат: ДД.ММ ЧЧ:ММ, например 25.12 18:00", reply_markup=akb.close_start_kb()
        )
        return
    await ask_close_end(message, state, start)


async def finish_close(
    event: Message | CallbackQuery, state: FSMContext, service: BookingService, end
) -> None:
    data = await state.get_data()
    start = datetime.fromisoformat(data["start"])
    try:
        table, conflicts = await service.close_table(data["table_id"], start, end)
    except BookingError as error:
        await show(event, str(error), akb.close_end_kb())
        return
    await state.clear()
    text = (
        f"🔒 {table.title} закрыт с {service.to_local(start):%d.%m %H:%M} "
        f"до {service.to_local(end):%d.%m %H:%M}."
    )
    if conflicts:
        text += "\n\n⚠️ <b>На это время уже есть брони</b> — перенесите их или свяжитесь с гостями:\n"
        text += "\n".join(
            f"• №{r.id}, {texts.short_label(service, r)}, {r.phone}" for r in conflicts
        )
    await show(event, text, akb.back_kb())


@router.callback_query(CloseTable.end, Pick.filter(F.field == "for"))
async def close_for(
    callback: CallbackQuery, callback_data: Pick, state: FSMContext, service: BookingService
):
    await callback.answer()
    start = datetime.fromisoformat((await state.get_data())["start"])
    end = max(start, service.now()) + timedelta(hours=int(callback_data.value))
    await finish_close(callback, state, service, end)


@router.message(CloseTable.end, F.text)
async def close_end_text(message: Message, state: FSMContext, service: BookingService):
    end = parse_moment(message.text, service)
    if end is None:
        await message.answer(
            "⚠️ Формат: ДД.ММ ЧЧ:ММ, например 25.12 23:00", reply_markup=akb.close_end_kb()
        )
        return
    await finish_close(message, state, service, end)


async def show_closed(callback: CallbackQuery, service: BookingService, note: str = "") -> None:
    closed = [
        t for t in await service.list_tables()
        if t.is_closed and t.closed_until and t.closed_until > service.now()
    ]
    if not closed:
        await show(callback, note + "✅ Закрытых столов нет.", akb.back_kb())
        return
    lines = "\n".join(
        f"• {t.title}: {service.to_local(t.closed_from):%d.%m %H:%M} — "
        f"{service.to_local(t.closed_until):%d.%m %H:%M}"
        for t in closed
    )
    await show(callback, f"{note}🔒 <b>Закрытые столы</b>\n{lines}", akb.closed_tables_kb(closed))


@router.callback_query(Adm.filter(F.action == "opened"))
async def closed_list(callback: CallbackQuery, state: FSMContext, service: BookingService):
    await callback.answer()
    await state.clear()
    await show_closed(callback, service)


@router.callback_query(Adm.filter(F.action == "open"))
async def open_table(callback: CallbackQuery, callback_data: Adm, service: BookingService):
    await service.open_table(callback_data.id)
    await callback.answer("Стол открыт")
    await show_closed(callback, service)


# ================= статистика =================

@router.callback_query(Adm.filter(F.action == "stats"))
async def statistics(callback: CallbackQuery, callback_data: Adm, service: BookingService):
    await callback.answer()
    days = 7 if callback_data.id == 7 else 1
    s = await service.stats(days)
    title = "за 7 дней" if days == 7 else "за сегодня"
    tables = "\n".join(
        f"{table.title}: {count} бр., {load:.0%}" for table, count, load in s.per_table
    )
    await show(
        callback,
        f"📊 <b>Статистика {title}</b>\n\n"
        f"Всего броней: <b>{s.total}</b>\n"
        f"🟢 Активных: {s.active}\n"
        f"✅ Завершённых: {s.completed}\n"
        f"🚫 Отменённых: {s.cancelled}\n"
        f"👥 Гостей (без отмен): {s.guests}\n"
        f"📈 Загрузка зала: <b>{s.load:.0%}</b>\n\n"
        f"<b>По столам</b>\n{tables}",
        akb.back_kb(),
    )
