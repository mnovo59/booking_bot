"""Тесты бизнес-логики: python -m unittest -v"""
import asyncio
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy.exc import IntegrityError

from config import Settings
from database.db import create_engine, create_session_factory, init_db
from database.models import Reservation
from services import rules
from services.booking import BookingError, BookingService


class ServiceTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = Settings(
            _env_file=None, bot_token="1:test", admin_ids="1",
            timezone="Asia/Yekaterinburg",
            database_url=f"sqlite+aiosqlite:///{Path(self.tmp.name, 't.db').as_posix()}",
        )
        self.engine = create_engine(self.settings.database_url)
        await init_db(self.engine)
        self.sessions = create_session_factory(self.engine)
        self.clock = datetime(2030, 1, 10, 8, 0)  # UTC = 13:00 в Екатеринбурге
        self.service = BookingService(self.sessions, self.settings, clock=lambda: self.clock)
        self.day = self.service.today()
        self.tables = await self.service.list_tables()

    async def asyncTearDown(self):
        await self.engine.dispose()
        self.tmp.cleanup()

    def book(self, table=0, hour=18, duration=120, guests=2, user_id=5, days=0):
        return self.service.create(
            table_id=self.tables[table].id, user_id=user_id, user_name="Тест",
            phone="+79990000000", guests=guests, duration=duration,
            start=self.service.to_utc(self.day + timedelta(days=days), hour),
        )

    async def test_seed(self):
        self.assertEqual(
            [(t.capacity, t.is_vip) for t in self.tables],
            [(c, False) for c in (4, 6, 4, 4, 4, 4, 6, 4, 4)] + [(9, True)],
        )

    async def test_large_party_gets_only_vip(self):
        start = self.service.to_utc(self.day, 18)
        free = await self.service.free_tables(start, 60, 7)
        self.assertEqual([t.is_vip for t in free], [True])

    async def test_overlap_rejected_but_adjacent_allowed(self):
        await self.book(hour=18, duration=120)
        with self.assertRaises(BookingError):
            await self.book(hour=19)
        await self.book(hour=20)
        await self.book(hour=16)

    async def test_race_only_one_wins(self):
        results = await asyncio.gather(
            *(self.book(user_id=i) for i in range(20)), return_exceptions=True
        )
        self.assertEqual(sum(isinstance(r, Reservation) for r in results), 1)
        self.assertTrue(all(isinstance(r, (Reservation, BookingError)) for r in results))

    async def test_database_trigger_blocks_overlap(self):
        res = await self.book()
        with self.assertRaises(IntegrityError):
            async with self.sessions() as session, session.begin():
                session.add(Reservation(
                    table_id=res.table_id, user_name="x", phone="+79990000000",
                    guests_count=1, start_time=res.start_time, end_time=res.end_time,
                    duration_minutes=60,
                ))

    async def test_past_and_far_future(self):
        for kwargs in ({"hour": 12}, {"days": 8}):
            with self.assertRaises(BookingError, msg=kwargs):
                await self.book(**kwargs)
        await self.book(days=7)

    async def test_round_the_clock(self):
        tomorrow = self.day + timedelta(days=1)
        self.assertEqual(await self.service.available_hours(tomorrow, 300, 2), list(range(24)))
        await self.book(hour=23, duration=180)  # переходит через полночь
        with self.assertRaises(BookingError):
            await self.book(hour=1, days=1)
        await self.book(hour=2, days=1)

    async def test_load_splits_at_midnight(self):
        await self.book(hour=23, duration=180)
        today = await self.service.stats(1)
        self.assertAlmostEqual(today.load, 60 / (24 * 60 * 10))
        self.clock += timedelta(days=1)
        next_day = await self.service.stats(1)
        self.assertEqual(next_day.total, 0)
        self.assertAlmostEqual(next_day.load, 120 / (24 * 60 * 10))

    async def test_expired_completed(self):
        res = await self.book(hour=14, duration=60)
        self.clock += timedelta(hours=5)
        await self.service.maintenance()
        async with self.sessions() as session:
            self.assertEqual((await session.get(Reservation, res.id)).status, "completed")

    async def test_reminder_once(self):
        res = await self.book(hour=18)
        self.assertEqual(await self.service.due_reminders(), [])
        self.clock = res.start_time - timedelta(minutes=30)
        self.assertEqual([r.id for r in await self.service.due_reminders()], [res.id])
        await self.service.mark_reminded(res.id)
        self.assertEqual(await self.service.due_reminders(), [])

    async def test_release_frees_table(self):
        res = await self.book(hour=14, duration=180)
        self.clock += timedelta(hours=1, minutes=30)  # 14:30, бронь идёт
        self.assertEqual((await self.service.release(res.id)).status, "completed")
        await self.book(hour=15)

    async def test_cancel_only_own(self):
        res = await self.book(user_id=5)
        with self.assertRaises(BookingError):
            await self.service.cancel(res.id, 6)
        await self.service.cancel(res.id, 5)
        await self.book()

    async def test_update(self):
        first, second = await self.book(hour=18), await self.book(table=2, hour=18)
        with self.assertRaises(BookingError):
            await self.service.update(second.id, table_id=first.table_id)
        with self.assertRaises(BookingError):
            await self.service.update(second.id, guests=7)
        moved = await self.service.update(second.id, duration=180, user_name="Новое имя")
        self.assertEqual(moved.end_time - moved.start_time, timedelta(hours=3))

    async def test_closed_table(self):
        start = self.service.to_utc(self.day, 18)
        table = self.tables[0]
        await self.service.close_table(table.id, start, start + timedelta(hours=2))
        with self.assertRaises(BookingError):
            await self.book(hour=19)
        await self.book(hour=20)
        self.clock = start + timedelta(hours=3)
        await self.service.maintenance()
        self.assertFalse((await self.service.list_tables())[0].is_closed)

    async def test_stats(self):
        await self.book(duration=120, guests=3)
        stats = await self.service.stats(1)
        self.assertEqual((stats.total, stats.guests), (1, 3))
        self.assertAlmostEqual(stats.load, 120 / (24 * 60 * 10))


class RulesTest(unittest.TestCase):
    def test_duration(self):
        self.assertEqual(rules.parse_duration("2,5"), 150)
        self.assertEqual(rules.parse_duration("5"), 300)
        for bad in ("0.5", "6", "2.1", "abc", "", "-1"):
            self.assertIsNone(rules.parse_duration(bad), bad)

    def test_phone(self):
        self.assertEqual(rules.normalize_phone("8 (912) 345-67-89"), "+79123456789")
        self.assertEqual(rules.normalize_phone("79123456789"), "+79123456789")
        self.assertIsNone(rules.normalize_phone("12345"))


if __name__ == "__main__":
    unittest.main()
