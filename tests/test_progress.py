import sqlite3
import tempfile
import unittest
from datetime import date
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord
from PIL import Image

from personalecho.bot import PersonalEcho
from personalecho.charts.daily import render_progress
from personalecho.cogs.daily import DailyCog
from personalecho.services.daily import DailyTasks
from personalecho.views.daily.progress import DailyProgressView
from tests.helpers import assert_card, card_text

TODAY = date(2026, 12, 4)


class ProgressStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "daily.sqlite3"
        self.store = DailyTasks(self.path)
        self.clock = patch.object(self.store, "today", return_value=TODAY)
        self.clock.start()

    def tearDown(self):
        self.clock.stop()
        self.store.db.close()
        self.temp.cleanup()

    def test_counts_only_lifetime_through_today_including_retirement_day(self):
        self.store.today.return_value = date(2026, 12, 1)
        first = self.store.add("閱讀")
        self.store.set_done(first.id, self.store.today(), True)
        self.store.today.return_value = date(2026, 12, 2)
        second = self.store.add("運動")
        self.store.set_done(first.id, self.store.today(), True)
        self.store.set_done(second.id, self.store.today(), True)
        self.store.set_done(second.id, self.store.today(), False)
        self.store.remove(first.id)
        self.store.today.return_value = TODAY
        self.store.set_note(second.id, TODAY, "還沒開始")
        report = self.store.progress()
        self.assertEqual(report.start, date(2026, 11, 30))
        self.assertEqual(report.end, date(2026, 12, 6))
        self.assertEqual([day.total for day in report.days], [0, 1, 2, 1, 1, 0, 0])
        self.assertEqual((report.completed, report.total, report.rate), (2, 5, 0.4))
        self.assertEqual(report.tracked_from, date(2026, 12, 1))
        self.store.db.close()
        self.store = DailyTasks(self.path)
        with patch.object(self.store, "today", return_value=TODAY):
            self.assertEqual(self.store.progress(), report)

    def test_month_boundaries_leap_year_and_week_crossing_year(self):
        for today, length in (
            (date(2024, 2, 29), 29),
            (date(2025, 2, 28), 28),
            (date(2026, 4, 30), 30),
            (TODAY, 31),
        ):
            self.store.today.return_value = today
            report = self.store.progress("month")
            self.assertEqual(len(report.days), length)
            self.assertEqual(report.start.day, 1)
            self.assertEqual(report.end.day, length)
            self.assertEqual((report.total, report.rate), (0, 0))
        self.store.today.return_value = date(2027, 1, 1)
        self.assertEqual(self.store.progress().start, date(2026, 12, 28))
        self.assertEqual(self.store.progress().end, date(2027, 1, 3))
        with self.assertRaises(ValueError):
            self.store.progress("year")

    def test_migration_preserves_history_and_tracks_old_active_tasks_from_upgrade(self):
        self.store.db.close()
        old_path = Path(self.temp.name) / "old.sqlite3"
        with sqlite3.connect(old_path) as db:
            db.executescript("""
                CREATE TABLE daily_tasks (id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE daily_entries (task_id INTEGER, day TEXT, done INTEGER,
                    note TEXT, PRIMARY KEY(task_id, day));
                INSERT INTO daily_tasks VALUES (1, '閱讀', 1), (2, '運動', 0);
                INSERT INTO daily_entries VALUES (1, '2026-12-01', 1, '第一章'),
                    (2, '2026-12-01', 1, '慢跑');
            """)
        db.close()
        with patch.object(DailyTasks, "today", return_value=TODAY):
            self.store = DailyTasks(old_path)
        with patch.object(self.store, "today", return_value=TODAY):
            report = self.store.progress()
            self.assertEqual((report.completed, report.total), (0, 1))
            self.assertEqual(report.tracked_from, TODAY)
            self.assertEqual(self.store.history(1)[1][0].note, "第一章")
            self.assertEqual(self.store.history(2)[1][0].note, "慢跑")
            self.assertGreater(self.store.add("新任務").id, 2)

    def test_both_chart_types_are_valid_png_with_and_without_data(self):
        for populated in (False, True):
            if populated:
                task = self.store.add("閱讀")
                self.store.set_done(task.id, TODAY, True)
            for period in ("week", "month"):
                png = render_progress(self.store.progress(period))
                self.assertTrue(png.startswith(b"\x89PNG"))
                with Image.open(BytesIO(png)) as image:
                    self.assertEqual(image.width, 1200)
                    self.assertGreaterEqual(image.height, 500)
                    image.verify()


class ProgressViewTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.bot = PersonalEcho(123)
        self.cog = DailyCog(self.bot)
        self.cog.store = DailyTasks(Path(self.temp.name) / "daily.sqlite3")
        self.clock = patch.object(self.cog.store, "today", return_value=TODAY)
        self.clock.start()
        with patch.object(self.cog, "cog_load", new=AsyncMock()):
            await self.bot.add_cog(self.cog)
        self.interaction = SimpleNamespace(
            user=SimpleNamespace(id=123),
            channel=Mock(spec=discord.DMChannel),
            message=SimpleNamespace(edit=AsyncMock(), delete=AsyncMock()),
            response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
            edit_original_response=AsyncMock(),
        )

    async def asyncTearDown(self):
        self.clock.stop()
        await self.bot.close()
        self.temp.cleanup()

    async def test_command_choices_default_week_and_upload_inside_card(self):
        command = self.bot.tree.get_command("daily").get_command("progress")
        parameter = command.parameters[0]
        self.assertFalse(parameter.required)
        self.assertEqual({choice.value for choice in parameter.choices}, {"week", "month"})
        with patch("personalecho.cogs.daily.render_progress", return_value=b"png"):
            await self.cog.progress.callback(self.cog, self.interaction)
        self.interaction.response.defer.assert_awaited_once_with(thinking=True)
        sent = self.interaction.followup.send.call_args.kwargs
        view = sent["view"]
        assert_card(self, view)
        self.assertIn("還沒有統計資料", card_text(view))
        self.assertEqual(sent["file"].filename, "daily-progress.png")
        gallery = next(
            item for item in view.walk_children() if isinstance(item, discord.ui.MediaGallery)
        )
        self.assertEqual(gallery.items[0].media.url, "attachment://daily-progress.png")
        view.stop()

    async def test_switch_replaces_attachment_and_timeout_disables_controls(self):
        view = DailyProgressView(self.bot, self.cog.store, self.cog.store.progress())
        self.interaction.user.id = 456
        self.assertFalse(await view.interaction_check(self.interaction))
        self.interaction.user.id = 123
        self.assertTrue(await view.interaction_check(self.interaction))
        with patch("personalecho.views.daily.progress.render_progress", return_value=b"png"):
            button = next(
                item
                for item in view.walk_children()
                if isinstance(item, discord.ui.Button) and item.label == "本月"
            )
            await button.callback(self.interaction)
        updated = self.interaction.edit_original_response.call_args.kwargs
        self.assertEqual(len(updated["attachments"]), 1)
        replacement = updated["view"]
        assert_card(self, replacement)
        self.assertTrue(view.is_finished())
        await replacement.on_timeout()
        self.assertTrue(
            all(
                item.disabled
                for item in replacement.walk_children()
                if isinstance(item, discord.ui.Button)
            )
        )
        self.interaction.message.delete.assert_awaited_once_with()
        replacement.stop()

    async def test_failed_upload_does_not_leave_an_unusable_replacement(self):
        view = DailyProgressView(self.bot, self.cog.store, self.cog.store.progress())
        self.interaction.edit_original_response.side_effect = RuntimeError("offline")
        with patch("personalecho.views.daily.progress.render_progress", return_value=b"png"):
            with self.assertRaises(RuntimeError):
                await view.switch_period(self.interaction, period="month")
        self.assertFalse(view.closed)
        self.assertFalse(view.is_finished())
        replacement = self.interaction.edit_original_response.call_args.kwargs["view"]
        self.assertTrue(replacement.is_finished())
        view.stop()
