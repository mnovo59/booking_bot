from aiogram.fsm.state import State, StatesGroup


class Booking(StatesGroup):
    """Общие шаги бронирования (для гостя и администратора)."""
    guests = State()
    duration = State()
    custom_duration = State()
    date = State()
    time = State()
    table = State()
    phone = State()      # только гость: кнопка «Отправить контакт»
    confirm = State()


class AdminBooking(StatesGroup):
    name = State()
    phone = State()


class EditReservation(StatesGroup):
    guests = State()
    duration = State()
    date = State()
    time = State()
    table = State()
    name = State()
    phone = State()


class CloseTable(StatesGroup):
    table = State()
    start = State()
    end = State()
