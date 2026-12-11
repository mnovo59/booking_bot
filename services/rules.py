"""Бизнес-правила и разбор пользовательского ввода (без обращений к базе)."""
import re
from datetime import date, datetime, timedelta

MAX_DAYS_AHEAD = 7
MIN_DURATION = 60
MAX_DURATION = 300
DURATION_STEP = 15
MAX_GUESTS = 9
VIP_ONLY_FROM = 7
REMINDER_BEFORE = timedelta(minutes=30)

WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def parse_guests(raw: str) -> int | None:
    raw = raw.strip()
    if not re.fullmatch(r"\d{1,2}", raw):
        return None
    value = int(raw)
    return value if 1 <= value <= MAX_GUESTS else None


def valid_duration(minutes: int) -> bool:
    return MIN_DURATION <= minutes <= MAX_DURATION and minutes % DURATION_STEP == 0


def parse_duration(raw: str) -> int | None:
    """'2,5' или '2.5' -> 150 минут. None, если значение недопустимо."""
    raw = raw.strip().lower().replace(",", ".").removesuffix("ч").strip()
    if not re.fullmatch(r"\d(\.\d{1,2})?", raw):
        return None
    minutes = float(raw) * 60
    if not minutes.is_integer():
        return None
    return int(minutes) if valid_duration(int(minutes)) else None


def normalize_phone(raw: str) -> str | None:
    """Приводит номер к виду +79991234567."""
    if not re.fullmatch(r"\+?[\d\s\-()]{10,20}", raw.strip()):
        return None
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits.startswith("8") and not raw.strip().startswith("+"):
        digits = "7" + digits[1:]
    elif len(digits) == 10 and digits.startswith("9"):
        digits = "7" + digits
    return f"+{digits}" if 10 <= len(digits) <= 15 else None


def clean_name(raw: str) -> str | None:
    name = " ".join(raw.split())
    return name if 2 <= len(name) <= 100 else None


def date_options(today: date) -> list[date]:
    return [today + timedelta(days=i) for i in range(MAX_DAYS_AHEAD + 1)]


def format_duration(minutes: int) -> str:
    return f"{minutes / 60:g} ч".replace(".", ",")


def format_date(value: date | datetime) -> str:
    return f"{value:%d.%m} ({WEEKDAYS[value.weekday()]})"


def parse_datetime(raw: str, today: date) -> datetime | None:
    """'25.12 18:30' -> datetime (год подбирается автоматически)."""
    match = re.fullmatch(r"\s*(\d{1,2})\.(\d{1,2})\s+(\d{1,2}):(\d{2})\s*", raw)
    if not match:
        return None
    day, month, hour, minute = map(int, match.groups())
    for year in (today.year, today.year + 1):
        try:
            value = datetime(year, month, day, hour, minute)
        except ValueError:
            continue
        if value.date() >= today - timedelta(days=1):
            return value
    return None
