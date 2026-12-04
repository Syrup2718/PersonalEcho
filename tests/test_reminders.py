import asyncio
import sqlite3
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord

from personalecho.bot import PersonalEcho
from personalecho.cogs.daily import DailyCog
from personalecho.cogs.reminders import RemindersCog
from personalecho.cogs.todo import TodoCog
from personalecho.services.daily import TAIPEI
from personalecho.services.reminders import Reminders
from personalecho.services.todos import Todo, Todos, parse_due
from personalecho.views.todo.list import TodoListView, due_label
from tests.helpers import assert_card, card_text

DAY = date(2026, 12, 4)


class DeadlineTests(unittest.TestCase):
    def test_old_database_migrates_without_losing_records_and_sorts_by_deadline(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "todos.sqlite3"
            db = sqlite3.connect(path)
            db.executescript("""
                CREATE TABLE todos (id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0);
                INSERT INTO todos VALUES (1, '舊待辦', 0), (2, '已完成', 1);
            """)
            db.close()
            store = Todos(path)
            try:
                self.assertEqual(
                    store.list_tasks(), [Todo(1, "舊待辦", False), Todo(2, "已完成", True)]
                )
                later = store.add("較晚", "2026-12-10")
                sooner = store.add("較近", "2026-12-05")
                self.assertEqual(
                    [task.id for task in store.list_tasks()], [sooner.id, later.id, 1, 2]
                )
                self.assertTrue(store.set_due(1, "2026-12-04"))
                self.assertEqual(store.list_tasks()[0].due, DAY)
                self.assertTrue(store.set_due(1, None))
                self.assertIsNone(next(task for task in store.list_tasks() if task.id == 1).due)
                self.assertFalse(store.set_due(999, None))
            finally:
                store.db.close()
            reopened = Todos(path)
            try:
                self.assertEqual(
                    next(t for t in reopened.list_tasks() if t.id == later.id).due,
                    date(2026, 12, 10),
                )
            finally:
                reopened.db.close()

    def test_deadline_validation_and_status_labels(self):
        for text in ("20261204", "2026-02-30", "2026-1-1", "", "tomorrow", "2026-12-04 20:00"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_due(text)
        self.assertEqual(parse_due("2024-02-29"), date(2024, 2, 29))
        self.assertIsNone(parse_due(None))
        for deadline, expected in (
            (date(2026, 12, 3), "已逾期"),
            (DAY, "今天到期"),
            (date(2026, 12, 5), "明天到期"),
        ):
            self.assertIn(expected, due_label(Todo(1, "測試", False, deadline), DAY))
        self.assertNotIn("逾期", due_label(Todo(1, "測試", True, date(2026, 12, 3)), DAY))

    def test_reminder_settings_validate_and_persist_with_delivery_state(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "reminders.sqlite3"
            store = Reminders(path)
            self.assertEqual(store.daily_settings(), ("20:00", True))
            for text in ("8:00", "24:00", "20:60", "20:00:00", "", "２０:００"):
                with self.subTest(text=text), self.assertRaises(ValueError):
                    store.set_daily(text, False)
                self.assertEqual(store.daily_settings(), ("20:00", True))
            self.assertEqual(store.set_daily("21:30", False), ("21:30", False))
            store.mark_sent("todo", DAY, ["digest", "1"])
            store.db.close()
            store = Reminders(path)
            try:
                self.assertEqual(store.daily_settings(), ("21:30", False))
                self.assertTrue(store.sent("todo", DAY))
                self.assertTrue(store.sent("todo", DAY, "1"))
                self.assertFalse(store.sent("todo", date(2026, 12, 5)))
            finally:
                store.db.close()


class ReminderTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.bot = PersonalEcho(123)
        self.todo = TodoCog(self.bot)
        self.daily = DailyCog(self.bot)
        self.reminders = RemindersCog(self.bot)
        with (
            patch("personalecho.cogs.reminders.Path.cwd", return_value=Path(self.temp.name)),
            patch.object(self.reminders.check_reminders, "start"),
        ):
            await self.bot.add_cog(self.todo)
            await self.bot.add_cog(self.daily)
            await self.bot.add_cog(self.reminders)
        self.clock = patch.object(self.daily.store, "today", return_value=DAY)
        self.clock.start()
        self.user = SimpleNamespace(
            send=AsyncMock(return_value=SimpleNamespace(edit=AsyncMock(), delete=AsyncMock()))
        )
        self.user_patch = patch.object(self.bot, "get_user", return_value=self.user)
        self.user_patch.start()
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
        self.user_patch.stop()
        await self.bot.close()
        self.temp.cleanup()

    def now(self, hour=8, minute=0):
        return datetime(2026, 12, 4, hour, minute, tzinfo=TAIPEI)

    async def test_morning_runs_once_and_does_not_repeat_tomorrow_notice(self):
        task = self.todo.store.add("明天交件", "2026-12-05")
        completed = self.todo.store.add("已完成", "2026-12-05")
        self.todo.store.complete(completed.id)
        await self.reminders.remind_todos(self.now(7, 59))
        self.user.send.assert_not_awaited()
        await self.reminders.remind_todos(self.now())
        self.user.send.assert_awaited_once()
        view = self.user.send.call_args.kwargs["view"]
        assert_card(self, view)
        self.assertIn("明天到期", card_text(view))
        self.assertNotIn("已完成", card_text(view))
        self.assertTrue(self.reminders.store.sent("due", DAY, f"{task.id}:2026-12-05"))
        await self.reminders.remind_todos(self.now(9))
        await self.reminders.remind_todos(self.now(9), due_only=True)
        self.assertEqual(self.user.send.await_count, 1)
        view.stop()

    async def test_due_notice_for_late_add_and_changed_date_but_not_removed_or_completed(self):
        await self.reminders.remind_todos(self.now())
        self.user.send.reset_mock()
        first = self.todo.store.add("晚點新增", "2026-12-05")
        changed = self.todo.store.add("更改日期", "2026-12-20")
        removed = self.todo.store.add("移除", "2026-12-05")
        self.todo.store.remove(removed.id)
        self.todo.store.set_due(changed.id, "2026-12-05")
        done = self.todo.store.add("已完成", "2026-12-05")
        self.todo.store.complete(done.id)
        await self.reminders.remind_todos(self.now(12), due_only=True)
        view = self.user.send.call_args.kwargs["view"]
        self.assertIn(first.text, card_text(view))
        self.assertIn(changed.text, card_text(view))
        self.assertNotIn(f"**#{removed.id}**", card_text(view))
        self.assertNotIn(done.text, card_text(view))
        await self.reminders.remind_todos(self.now(12, 1), due_only=True)
        self.assertEqual(self.user.send.await_count, 1)
        view.stop()

    async def test_failed_page_retries_only_unsent_items(self):
        for i in range(6):
            self.todo.store.add(f"項目{i}")
        self.user.send.side_effect = [
            SimpleNamespace(edit=AsyncMock(), delete=AsyncMock()),
            RuntimeError("offline"),
        ]
        with self.assertRaises(RuntimeError):
            await self.reminders.remind_todos(self.now())
        self.assertFalse(self.reminders.store.sent("todo", DAY))
        self.assertTrue(self.reminders.store.sent("todo", DAY, "1"))
        self.assertFalse(self.reminders.store.sent("todo", DAY, "6"))
        self.user.send.side_effect = None
        self.user.send.reset_mock()
        await self.reminders.remind_todos(self.now(8, 1))
        self.user.send.assert_awaited_once()
        view = self.user.send.call_args.kwargs["view"]
        self.assertIn("項目5", card_text(view))
        self.assertNotIn("項目0", card_text(view))
        self.assertTrue(self.reminders.store.sent("todo", DAY))
        view.stop()

    async def test_daily_custom_time_disable_and_once_per_day(self):
        self.daily.store.add("閱讀")
        self.reminders.store.set_daily("21:30", False)
        await self.reminders.remind_daily(self.now(22))
        self.user.send.assert_not_awaited()
        self.reminders.store.set_daily(None, True)
        await self.reminders.remind_daily(self.now(21, 29))
        self.user.send.assert_not_awaited()
        await self.reminders.remind_daily(self.now(21, 30))
        self.user.send.assert_awaited_once()
        view = self.user.send.call_args.kwargs["view"]
        assert_card(self, view)
        self.assertIn("閱讀", card_text(view))
        self.interaction.user.id = 456
        self.assertFalse(await view.interaction_check(self.interaction))
        self.interaction.user.id = 123
        self.assertTrue(await view.interaction_check(self.interaction))
        button = next(item for item in view.walk_children() if isinstance(item, discord.ui.Button))
        await button.callback(self.interaction)
        self.assertTrue(self.daily.store.list_tasks(DAY)[0].done)
        self.interaction.edit_original_response.call_args.kwargs["view"].stop()
        await self.reminders.remind_daily(self.now(23))
        self.assertEqual(self.user.send.await_count, 1)

    async def test_daily_empty_or_all_done_is_quiet_and_resets_next_day(self):
        task = self.daily.store.add("閱讀")
        self.daily.store.set_done(task.id, DAY, True)
        await self.reminders.remind_daily(self.now(20))
        self.user.send.assert_not_awaited()
        self.assertTrue(self.reminders.store.sent("daily", DAY))
        tomorrow = date(2026, 12, 5)
        self.daily.store.today.return_value = tomorrow
        await self.reminders.remind_daily(datetime(2026, 12, 5, 20, tzinfo=TAIPEI))
        self.user.send.assert_awaited_once()
        self.user.send.call_args.kwargs["view"].stop()

    async def test_commands_edit_deadlines_and_reminder_settings(self):
        await self.todo.add.callback(self.todo, self.interaction, "交件", "2026-12-05")
        task = self.todo.store.list_tasks()[0]
        self.assertEqual(task.due, date(2026, 12, 5))
        await self.todo.deadline.callback(self.todo, self.interaction, task.id, "2026-12-06")
        self.assertEqual(self.todo.store.list_tasks()[0].due, date(2026, 12, 6))
        await self.todo.deadline.callback(self.todo, self.interaction, task.id)
        self.assertEqual(self.todo.store.list_tasks()[0].due, date(2026, 12, 6))
        await self.daily.reminder.callback(self.daily, self.interaction, "22:15", False)
        self.assertEqual(self.reminders.store.daily_settings(), ("22:15", False))
        await self.daily.reminder.callback(self.daily, self.interaction)
        self.assertEqual(self.reminders.store.daily_settings(), ("22:15", False))
        for call in self.interaction.followup.send.call_args_list:
            assert_card(self, call.kwargs["view"])

    async def test_default_time_restart_dedupe_and_overdue_morning_labels(self):
        self.assertEqual(self.reminders.store.daily_settings(), ("20:00", True))
        self.todo.store.add("逾期", "2026-12-03")
        self.todo.store.add("今天", "2026-12-04")
        await self.reminders.remind_todos(self.now(15))
        view = self.user.send.call_args.kwargs["view"]
        self.assertIn("已逾期", card_text(view))
        self.assertIn("今天到期", card_text(view))
        self.reminders.store.db.close()
        self.reminders.store = Reminders(Path(self.temp.name) / "data/reminders.sqlite3")
        await self.reminders.remind_todos(self.now(16))
        self.assertEqual(self.user.send.await_count, 1)
        view.stop()

    async def test_ready_gate_and_shutdown(self):
        with patch.object(self.bot, "wait_until_ready", new=AsyncMock()):
            waiting = asyncio.create_task(self.reminders.before_reminders())
            await asyncio.sleep(0)
            self.assertFalse(waiting.done())
            self.bot.chat_ready.set()
            await waiting
        connection = self.reminders.store.db
        await self.reminders.cog_unload()
        with self.assertRaises(sqlite3.ProgrammingError):
            connection.execute("SELECT 1")

    async def test_failed_send_does_not_record_delivery_and_other_kinds_still_run(self):
        self.todo.store.add("待辦")
        self.daily.store.add("閱讀")
        self.user.send.side_effect = [
            RuntimeError("offline"),
            SimpleNamespace(edit=AsyncMock(), delete=AsyncMock()),
        ]
        clock = Mock()
        clock.now.return_value = self.now(20)
        with patch.dict(self.reminders.check_reminders.coro.__globals__, datetime=clock):
            with self.assertLogs("personalecho.cogs.reminders", level="WARNING"):
                await self.reminders.check_reminders()
            clock.now.assert_called_once_with(TAIPEI)
        self.assertFalse(self.reminders.store.sent("todo", DAY))
        self.assertTrue(self.reminders.store.sent("daily", DAY))
        self.user.send.call_args.kwargs["view"].stop()

    async def test_due_cards_with_long_text_fit_limits(self):
        tasks = [self.todo.store.add("*" * 200, "2026-12-05") for _ in range(5)]
        view = TodoListView(self.bot, self.todo.store, tasks)
        assert_card(self, view)
        view.stop()
