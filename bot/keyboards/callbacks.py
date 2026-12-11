from aiogram.filters.callback_data import CallbackData


class Menu(CallbackData, prefix="m"):
    action: str


class Pick(CallbackData, prefix="p"):
    """Выбор значения на шаге диалога."""
    field: str
    value: str


class My(CallbackData, prefix="my"):
    action: str
    res_id: int


class Adm(CallbackData, prefix="a"):
    action: str
    id: int = 0
