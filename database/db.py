"""Подключение к SQLite, создание схемы и начальное заполнение."""
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from database.models import Base, Table

# (номер, вместимость, VIP). VIP-стол хранится под номером 10.
DEFAULT_TABLES = [
    (1, 4, False), (2, 6, False), (3, 4, False), (4, 4, False), (5, 4, False),
    (6, 4, False), (7, 6, False), (8, 4, False), (9, 4, False), (10, 9, True),
]

# Страховка на уровне базы: две активные брони одного стола не могут пересекаться,
# даже если запущено несколько процессов или в коде появится ошибка.
_OVERLAP_CHECK = """
CREATE TRIGGER IF NOT EXISTS {name}
BEFORE {event} ON reservations
WHEN NEW.status = 'active'
BEGIN
    SELECT RAISE(ABORT, 'reservation_overlap')
    WHERE EXISTS (
        SELECT 1 FROM reservations r
        WHERE r.table_id = NEW.table_id
          AND r.status = 'active'
          AND r.id IS NOT NEW.id
          AND r.start_time < NEW.end_time
          AND r.end_time > NEW.start_time
    );
END
"""


def create_engine(url: str) -> AsyncEngine:
    engine = create_async_engine(url)

    @event.listens_for(engine.sync_engine, "connect")
    def set_pragmas(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()

    return engine


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker:
    return async_sessionmaker(engine, expire_on_commit=False)


async def init_db(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text(_OVERLAP_CHECK.format(name="trg_overlap_insert", event="INSERT")))
        await conn.execute(text(_OVERLAP_CHECK.format(
            name="trg_overlap_update",
            event="UPDATE OF table_id, start_time, end_time, status",
        )))

    async with create_session_factory(engine)() as session, session.begin():
        if await session.scalar(select(Table.id).limit(1)) is None:
            session.add_all(
                Table(number=n, capacity=c, is_vip=v) for n, c, v in DEFAULT_TABLES
            )
