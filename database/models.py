"""ORM-модели. Все даты в базе хранятся в UTC (без tzinfo)."""
from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import BigInteger, ForeignKey, Index, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ReservationStatus(StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class Base(DeclarativeBase):
    pass


class Table(Base):
    __tablename__ = "tables"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[int] = mapped_column(unique=True)
    capacity: Mapped[int]
    is_vip: Mapped[bool] = mapped_column(default=False)
    is_closed: Mapped[bool] = mapped_column(default=False)
    closed_from: Mapped[datetime | None]
    closed_until: Mapped[datetime | None]

    @property
    def title(self) -> str:
        return "VIP-стол" if self.is_vip else f"Стол №{self.number}"

    def is_closed_for(self, start: datetime, end: datetime) -> bool:
        """Пересекается ли интервал с закрытием стола."""
        if not self.is_closed or self.closed_until is None:
            return False
        closed_from = self.closed_from or datetime.min
        return start < self.closed_until and end > closed_from


class Reservation(Base):
    __tablename__ = "reservations"
    __table_args__ = (Index("ix_res_table_time", "table_id", "status", "start_time"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    table_id: Mapped[int] = mapped_column(ForeignKey("tables.id"))
    user_id: Mapped[int | None] = mapped_column(BigInteger, index=True)  # None — бронь по звонку
    user_name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(20))
    guests_count: Mapped[int]
    start_time: Mapped[datetime]
    end_time: Mapped[datetime]
    duration_minutes: Mapped[int]
    status: Mapped[str] = mapped_column(String(10), default=ReservationStatus.ACTIVE)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    reminder_sent: Mapped[bool] = mapped_column(default=False)

    table: Mapped[Table] = relationship(lazy="joined")
