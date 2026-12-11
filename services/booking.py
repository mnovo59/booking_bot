"""Вся работа с бронями и столами. Обработчики Telegram обращаются только сюда."""
import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

import pytz
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from config import Settings
from database.models import Reservation, ReservationStatus as Status, Table, utcnow
from services import rules


class BookingError(Exception):
    """Ошибка с понятным пользователю текстом."""


BUSY_MESSAGE = "😔 Этот стол на выбранное время уже занят. Выберите другой стол или время."


@dataclass
class Stats:
    total: int
    active: int
    completed: int
    cancelled: int
    guests: int
    load: float  # общая загрузка, 0..1
    per_table: list[tuple[Table, int, float]]  # стол, число броней, загрузка


class BookingService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        settings: Settings,
        clock: Callable[[], datetime] = utcnow,
    ):
        self.sessions = sessions
        self.settings = settings
        self.now = clock
        # Проверка занятости и запись выполняются строго по очереди (защита от гонки).
        self._lock = asyncio.Lock()

    # ---------- время ----------

    def to_local(self, value: datetime) -> datetime:
        return pytz.utc.localize(value).astimezone(self.settings.tz)

    def to_utc(self, day: date, hour: int, minute: int = 0) -> datetime:
        local = self.settings.tz.localize(datetime.combine(day, time(hour, minute)))
        return local.astimezone(pytz.utc).replace(tzinfo=None)

    def today(self) -> date:
        return self.to_local(self.now()).date()

    def check_start(self, start: datetime) -> None:
        if start <= self.now():
            raise BookingError("⏳ Это время уже прошло. Выберите другое.")
        if self.to_local(start).date() > self.today() + timedelta(days=rules.MAX_DAYS_AHEAD):
            raise BookingError(
                f"📅 Бронировать можно не более чем на {rules.MAX_DAYS_AHEAD} дней вперёд."
            )

    @staticmethod
    def _check_values(guests: int, duration: int) -> None:
        if not 1 <= guests <= rules.MAX_GUESTS:
            raise BookingError(f"👥 Гостей может быть от 1 до {rules.MAX_GUESTS}.")
        if not rules.valid_duration(duration):
            raise BookingError("⏱ Длительность — от 1 до 5 часов с шагом 15 минут.")

    # ---------- свободные столы ----------

    async def _free_tables(
        self,
        session: AsyncSession,
        start: datetime,
        duration: int,
        guests: int,
        exclude_id: int | None = None,
    ) -> list[Table]:
        end = start + timedelta(minutes=duration)
        query = select(Table).where(Table.capacity >= guests).order_by(Table.number)
        if guests >= rules.VIP_ONLY_FROM:
            query = query.where(Table.is_vip.is_(True))
        tables = (await session.scalars(query)).all()

        busy_query = select(Reservation.table_id).where(
            Reservation.status == Status.ACTIVE,
            Reservation.start_time < end,
            Reservation.end_time > start,
        )
        if exclude_id is not None:
            busy_query = busy_query.where(Reservation.id != exclude_id)
        busy = set((await session.scalars(busy_query)).all())

        return [t for t in tables if t.id not in busy and not t.is_closed_for(start, end)]

    async def free_tables(self, start: datetime, duration: int, guests: int) -> list[Table]:
        async with self.sessions() as session:
            return await self._free_tables(session, start, duration, guests)

    async def available_hours(
        self, day: date, duration: int, guests: int, exclude_id: int | None = None
    ) -> list[int]:
        """Только те часы, на которые есть хотя бы один свободный подходящий стол."""
        result = []
        async with self.sessions() as session:
            for hour in range(24):
                start = self.to_utc(day, hour)
                if start > self.now() and await self._free_tables(
                    session, start, duration, guests, exclude_id
                ):
                    result.append(hour)
        return result

    # ---------- брони ----------

    async def create(
        self,
        *,
        table_id: int,
        user_id: int | None,
        user_name: str,
        phone: str,
        guests: int,
        start: datetime,
        duration: int,
    ) -> Reservation:
        self._check_values(guests, duration)
        async with self._lock:
            self.check_start(start)
            try:
                async with self.sessions() as session, session.begin():
                    free = await self._free_tables(session, start, duration, guests)
                    table = next((t for t in free if t.id == table_id), None)
                    if table is None:
                        raise BookingError(BUSY_MESSAGE)
                    reservation = Reservation(
                        table=table,
                        user_id=user_id,
                        user_name=user_name[:100],
                        phone=phone,
                        guests_count=guests,
                        start_time=start,
                        end_time=start + timedelta(minutes=duration),
                        duration_minutes=duration,
                        # Если до начала меньше 30 минут, напоминать уже незачем.
                        reminder_sent=start - self.now() <= rules.REMINDER_BEFORE,
                    )
                    session.add(reservation)
            except IntegrityError as error:
                raise BookingError(BUSY_MESSAGE) from error
        return reservation

    async def update(
        self,
        reservation_id: int,
        *,
        table_id: int | None = None,
        guests: int | None = None,
        start: datetime | None = None,
        duration: int | None = None,
        user_name: str | None = None,
        phone: str | None = None,
    ) -> Reservation:
        async with self._lock:
            try:
                async with self.sessions() as session, session.begin():
                    res = await self._get_active(session, reservation_id)
                    if user_name is not None:
                        res.user_name = user_name
                    if phone is not None:
                        res.phone = phone

                    if any(v is not None for v in (table_id, guests, start, duration)):
                        new_table = res.table_id if table_id is None else table_id
                        new_guests = res.guests_count if guests is None else guests
                        new_start = res.start_time if start is None else start
                        new_duration = res.duration_minutes if duration is None else duration
                        self._check_values(new_guests, new_duration)
                        if start is not None:
                            self.check_start(new_start)
                        new_end = new_start + timedelta(minutes=new_duration)
                        if new_end <= self.now():
                            raise BookingError("⏳ С такими параметрами бронь уже закончилась бы.")

                        free = await self._free_tables(
                            session, new_start, new_duration, new_guests, exclude_id=res.id
                        )
                        table = next((t for t in free if t.id == new_table), None)
                        if table is None:
                            raise BookingError(
                                "🚫 Стол занят, закрыт или не подходит по числу гостей. "
                                "Сначала выберите другой стол или время."
                            )
                        res.table = table
                        res.guests_count = new_guests
                        res.start_time = new_start
                        res.end_time = new_end
                        res.duration_minutes = new_duration
                        if start is not None:
                            res.reminder_sent = new_start - self.now() <= rules.REMINDER_BEFORE
            except IntegrityError as error:
                raise BookingError(BUSY_MESSAGE) from error
        return res

    async def tables_for_edit(self, reservation_id: int) -> list[Table]:
        async with self.sessions() as session:
            res = await self._get_active(session, reservation_id)
            return await self._free_tables(
                session, res.start_time, res.duration_minutes, res.guests_count, exclude_id=res.id
            )

    async def _get_active(self, session: AsyncSession, reservation_id: int) -> Reservation:
        res = await session.get(Reservation, reservation_id)
        if res is None or res.status != Status.ACTIVE or res.end_time <= self.now():
            raise BookingError("ℹ️ Эта бронь уже завершена или отменена.")
        return res

    async def get_active(self, reservation_id: int) -> Reservation:
        async with self.sessions() as session:
            return await self._get_active(session, reservation_id)

    async def list_active(self, user_id: int | None = None) -> list[Reservation]:
        query = (
            select(Reservation)
            .where(Reservation.status == Status.ACTIVE, Reservation.end_time > self.now())
            .order_by(Reservation.start_time, Reservation.table_id)
        )
        if user_id is not None:
            query = query.where(Reservation.user_id == user_id)
        async with self.sessions() as session:
            return list((await session.scalars(query)).all())

    async def cancel(self, reservation_id: int, user_id: int) -> Reservation:
        """Отмена гостем — только своей брони."""
        async with self._lock, self.sessions() as session, session.begin():
            res = await self._get_active(session, reservation_id)
            if res.user_id != user_id:
                raise BookingError("⛔ Это не ваша бронь.")
            res.status = Status.CANCELLED
        return res

    async def release(self, reservation_id: int) -> Reservation:
        """«Стол освободился»: начатая бронь завершается, будущая — отменяется."""
        async with self._lock, self.sessions() as session, session.begin():
            res = await self._get_active(session, reservation_id)
            if res.start_time > self.now():
                res.status = Status.CANCELLED
            else:
                res.status = Status.COMPLETED
                res.end_time = self.now()
        return res

    # ---------- столы ----------

    async def list_tables(self) -> list[Table]:
        async with self.sessions() as session:
            return list((await session.scalars(select(Table).order_by(Table.number))).all())

    async def close_table(
        self, table_id: int, start: datetime, end: datetime
    ) -> tuple[Table, list[Reservation]]:
        """Закрывает стол и возвращает брони, попавшие в период закрытия."""
        if end <= max(start, self.now()):
            raise BookingError("⏳ Окончание закрытия должно быть в будущем и позже начала.")
        async with self._lock, self.sessions() as session, session.begin():
            table = await session.get(Table, table_id)
            if table is None:
                raise BookingError("Стол не найден.")
            table.is_closed, table.closed_from, table.closed_until = True, start, end
            conflicts = (await session.scalars(
                select(Reservation).where(
                    Reservation.table_id == table_id,
                    Reservation.status == Status.ACTIVE,
                    Reservation.start_time < end,
                    Reservation.end_time > max(start, self.now()),
                ).order_by(Reservation.start_time)
            )).all()
        return table, list(conflicts)

    async def open_table(self, table_id: int) -> None:
        async with self._lock, self.sessions() as session, session.begin():
            await session.execute(
                update(Table).where(Table.id == table_id)
                .values(is_closed=False, closed_from=None, closed_until=None)
            )

    # ---------- фоновые задачи ----------

    async def maintenance(self) -> None:
        """Завершает просроченные брони и открывает столы после закрытия."""
        now = self.now()
        async with self._lock, self.sessions() as session, session.begin():
            await session.execute(
                update(Reservation)
                .where(Reservation.status == Status.ACTIVE, Reservation.end_time <= now)
                .values(status=Status.COMPLETED)
            )
            await session.execute(
                update(Table).where(Table.is_closed.is_(True), Table.closed_until <= now)
                .values(is_closed=False, closed_from=None, closed_until=None)
            )

    async def due_reminders(self) -> list[Reservation]:
        now = self.now()
        async with self.sessions() as session:
            return list((await session.scalars(
                select(Reservation).where(
                    Reservation.status == Status.ACTIVE,
                    Reservation.reminder_sent.is_(False),
                    Reservation.user_id.is_not(None),
                    Reservation.start_time > now,
                    Reservation.start_time <= now + rules.REMINDER_BEFORE,
                )
            )).all())

    async def mark_reminded(self, reservation_id: int) -> None:
        async with self.sessions() as session, session.begin():
            await session.execute(
                update(Reservation).where(Reservation.id == reservation_id)
                .values(reminder_sent=True)
            )

    # ---------- статистика ----------

    async def stats(self, days: int) -> Stats:
        """За последние `days` календарных дней, включая сегодняшний."""
        first_day = self.today() - timedelta(days=days - 1)
        begin = self.to_utc(first_day, 0)
        finish = self.to_utc(self.today() + timedelta(days=1), 0)
        capacity_minutes = 24 * 60 * days  # заведение работает круглосуточно

        async with self.sessions() as session:
            tables = (await session.scalars(select(Table).order_by(Table.number))).all()
            # Все брони, задевающие период: в том числе начавшиеся накануне вечером.
            overlapping = (await session.scalars(
                select(Reservation).where(
                    Reservation.start_time < finish, Reservation.end_time > begin
                )
            )).all()

        # Счётчики — по дате начала, загрузка — по времени, попавшему в период.
        rows = [r for r in overlapping if r.start_time >= begin]
        valid = [r for r in rows if r.status != Status.CANCELLED]
        occupied = [r for r in overlapping if r.status != Status.CANCELLED]
        per_table, total_minutes = [], 0.0
        for table in tables:
            count = sum(r.table_id == table.id for r in valid)
            minutes = sum(
                (min(r.end_time, finish) - max(r.start_time, begin)).total_seconds() / 60
                for r in occupied if r.table_id == table.id
            )
            total_minutes += minutes
            per_table.append((table, count, min(minutes / capacity_minutes, 1.0)))

        return Stats(
            total=len(rows),
            active=sum(r.status == Status.ACTIVE for r in rows),
            completed=sum(r.status == Status.COMPLETED for r in rows),
            cancelled=len(rows) - len(valid),
            guests=sum(r.guests_count for r in valid),
            load=min(total_minutes / (capacity_minutes * len(tables)), 1.0) if tables else 0.0,
            per_table=per_table,
        )
