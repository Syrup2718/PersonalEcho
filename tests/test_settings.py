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
from personalecho.services.daily import TAIPEI, DailyTasks
from personalecho.services.reminders import Reminders
from personalecho.services.todos import Todos
from personalecho.views.daily.reminder import DailyReminderView
from personalecho.views.todo.deadline import DeadlineView
from personalecho.views.todo.list import TodoListView
from tests.helpers import assert_card, card_text


def button(view, label):
    return next(
        item
        for item in view.walk_children()
        if isinstance(item, discord.ui.Button) and item.label == label
    )


class SettingsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        folder = Path(self.temp.name)
        self.bot = PersonalEcho(123)
        self.todo = TodoCog(self.bot)
        self.todo.store = Todos(folder / "todos.sqlite3")
        self.daily = DailyCog(self.bot)
        self.daily.store = DailyTasks(folder / "daily.sqlite3")
        self.reminders = RemindersCog(self.bot)
        self.reminders.store = Reminders(folder / "reminders.sqlite3")
        for cog in (self.todo, self.daily, self.reminders):
            with patch.object(cog, "cog_load", new=AsyncMock()):
                await self.bot.add_cog(cog)
        self.interaction = SimpleNamespace(
            user=SimpleNamespace(id=123),
            channel=Mock(spec=discord.DMChannel),
            message=SimpleNamespace(edit=AsyncMock(), delete=AsyncMock()),
            response=SimpleNamespace(
                defer=AsyncMock(), send_message=AsyncMock(), send_modal=AsyncMock()
            ),
            followup=SimpleNamespace(send=AsyncMock()),
            edit_original_response=AsyncMock(),
            original_response=AsyncMock(
                return_value=SimpleNamespace(edit=AsyncMock(), delete=AsyncMock())
            ),
        )

    async def asyncTearDown(self):
        await self.bot.close()
        self.temp.cleanup()

    async def test_deadline_card_presets_clear_and_repeated_click(self):
        task = self.todo.store.add("交件")
        view = DeadlineView(self.bot, self.todo.store, task)
        assert_card(self, view)
        self.assertTrue(button(view, "清除").disabled)
        clock = Mock()
        clock.now.return_value = datetime(2026, 12, 4, 20, tzinfo=TAIPEI)
        with patch.dict(view.choose_day.__func__.__globals__, datetime=clock):
            await button(view, "明天").callback(self.interaction)
        self.assertEqual(self.todo.store.list_tasks()[0].due, date(2026, 12, 5))
        updated = self.interaction.edit_original_response.call_args.kwargs["view"]
        assert_card(self, updated)
        self.assertIn("2026-12-05", card_text(updated))
        with self.assertRaises(ValueError):
            await view.apply(self.interaction, due="2026-12-20")
        self.assertEqual(self.todo.store.list_tasks()[0].due, date(2026, 12, 5))
        await button(updated, "清除").callback(self.interaction)
        self.assertIsNone(self.todo.store.list_tasks()[0].due)
        self.interaction.edit_original_response.call_args.kwargs["view"].stop()

    async def test_deadline_modal_validates_and_respects_permissions_and_timeout(self):
        task = self.todo.store.add("交件", "2026-12-10")
        view = DeadlineView(self.bot, self.todo.store, task)
        await button(view, "自訂日期").callback(self.interaction)
        modal = self.interaction.response.send_modal.call_args.args[0]
        self.assertIsInstance(modal.children[0], discord.ui.Label)
        self.assertEqual(modal.input.default, "2026-12-10")
        self.interaction.user.id = 456
        self.assertFalse(await modal.interaction_check(self.interaction))
        self.interaction.user.id = 123
        self.interaction.channel = Mock(spec=discord.TextChannel)
        self.assertFalse(await modal.interaction_check(self.interaction))
        self.interaction.channel = Mock(spec=discord.DMChannel)
        self.assertTrue(await modal.interaction_check(self.interaction))
        modal.input._value = "2026-02-30"
        with self.assertRaises(ValueError):
            await modal.on_submit(self.interaction)
        self.assertEqual(self.todo.store.list_tasks()[0].due, date(2026, 12, 10))
        modal.input._value = "2026-12-12"
        await modal.on_submit(self.interaction)
        self.assertEqual(self.todo.store.list_tasks()[0].due, date(2026, 12, 12))
        updated = self.interaction.edit_original_response.call_args.kwargs["view"]
        updated.message = self.interaction.message
        await updated.custom_date(self.interaction)
        pending = self.interaction.response.send_modal.call_args.args[0]
        await updated.on_timeout()
        self.assertFalse(await pending.interaction_check(self.interaction))
        self.assertTrue(
            all(
                item.disabled
                for item in updated.walk_children()
                if isinstance(item, discord.ui.Button)
            )
        )
        pending.stop()
        modal.stop()
        updated.stop()

    async def test_deleted_task_is_not_recreated_and_edit_failures_leave_retry_available(self):
        task = self.todo.store.add("交件")
        view = DeadlineView(self.bot, self.todo.store, task)
        self.interaction.edit_original_response.side_effect = RuntimeError("offline")
        with self.assertRaises(RuntimeError):
            await view.apply(self.interaction, due="2026-12-10")
        self.assertFalse(view.closed)
        self.assertTrue(
            self.interaction.edit_original_response.call_args.kwargs["view"].is_finished()
        )
        self.todo.store.remove(task.id)
        with self.assertRaises(ValueError):
            await view.apply(self.interaction, due="2026-12-12")
        self.assertEqual(self.todo.store.list_tasks(), [])
        view.stop()

    async def test_deadline_entry_does_not_clear_existing_date(self):
        task = self.todo.store.add("交件", "2026-12-10")
        await self.todo.deadline.callback(self.todo, self.interaction, task.id)
        panel = self.interaction.followup.send.call_args.kwargs["view"]
        assert_card(self, panel)
        self.assertEqual(self.todo.store.list_tasks()[0].due, date(2026, 12, 10))
        listing = TodoListView(self.bot, self.todo.store, [task])
        await button(listing, "截止日").callback(self.interaction)
        opened = self.interaction.response.send_message.call_args.kwargs["view"]
        self.assertIsInstance(opened, DeadlineView)
        self.assertFalse(listing.is_finished())
        panel.stop()
        opened.stop()
        listing.stop()

    async def test_reminder_toggle_custom_time_and_default_preserve_enabled_state(self):
        view = DailyReminderView(self.bot, self.reminders.store)
        assert_card(self, view)
        self.assertTrue(button(view, "預設 20:00").disabled)
        await button(view, "暫停提醒").callback(self.interaction)
        paused = self.interaction.edit_original_response.call_args.kwargs["view"]
        self.assertEqual(self.reminders.store.daily_settings(), ("20:00", False))
        await button(paused, "修改時間").callback(self.interaction)
        modal = self.interaction.response.send_modal.call_args.args[0]
        self.assertIsInstance(modal.children[0], discord.ui.Label)
        self.assertTrue(await modal.interaction_check(self.interaction))
        modal.input._value = "25:00"
        with self.assertRaises(ValueError):
            await modal.on_submit(self.interaction)
        self.assertEqual(self.reminders.store.daily_settings(), ("20:00", False))
        modal.input._value = "21:30"
        await modal.on_submit(self.interaction)
        updated = self.interaction.edit_original_response.call_args.kwargs["view"]
        self.assertEqual(self.reminders.store.daily_settings(), ("21:30", False))
        self.assertIn("21:30", card_text(updated))
        await button(updated, "預設 20:00").callback(self.interaction)
        reset = self.interaction.edit_original_response.call_args.kwargs["view"]
        self.assertEqual(self.reminders.store.daily_settings(), ("20:00", False))
        await button(reset, "啟用提醒").callback(self.interaction)
        self.assertEqual(self.reminders.store.daily_settings(), ("20:00", True))
        self.interaction.edit_original_response.call_args.kwargs["view"].stop()
        modal.stop()

    async def test_reminder_card_from_daily_list(self):
        self.daily.store.add("閱讀")
        await self.daily.list_tasks.callback(self.daily, self.interaction)
        listing = self.interaction.followup.send.call_args.kwargs["view"]
        await button(listing, "提醒設定").callback(self.interaction)
        settings = self.interaction.followup.send.call_args.kwargs["view"]
        self.assertIsInstance(settings, DailyReminderView)
        assert_card(self, settings)
        self.interaction.user.id = 456
        self.assertFalse(await settings.interaction_check(self.interaction))
        settings.message = self.interaction.message
        await settings.on_timeout()
        self.assertTrue(
            all(
                item.disabled
                for item in settings.walk_children()
                if isinstance(item, discord.ui.Button)
            )
        )
        self.interaction.message.delete.assert_awaited_once_with()
        settings.stop()
        listing.stop()

    async def test_daily_progress_button_opens_existing_progress_command(self):
        self.daily.store.add("閱讀")
        await self.daily.list_tasks.callback(self.daily, self.interaction)
        listing = self.interaction.followup.send.call_args.kwargs["view"]
        assert_card(self, listing)
        with patch.object(self.daily.progress, "_callback", new=AsyncMock()) as callback:
            await button(listing, "進度圖").callback(self.interaction)
            callback.assert_awaited_once_with(self.daily, self.interaction)
        self.assertFalse(listing.is_finished())
        listing.stop()
