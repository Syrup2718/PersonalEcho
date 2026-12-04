import tempfile
import unittest
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord

from personalecho.bot import PersonalEcho
from personalecho.cogs.assistant import Assistant
from personalecho.cogs.daily import DailyCog
from personalecho.services.daily import TAIPEI, DailyEntry, DailyTasks
from personalecho.views.daily.history import DailyHistoryView
from personalecho.views.daily.list import DailyListView
from tests.helpers import assert_card, card_text, card_title

TODAY = date(2026, 12, 4)
TOMORROW = date(2026, 12, 5)


class DailyStoreTests(unittest.TestCase):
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

    def test_new_day_has_fresh_state_and_keeps_history(self):
        task = self.store.add("每天閱讀")
        self.assertTrue(self.store.set_note(task.id, TODAY, "讀到第 20 頁"))
        self.assertTrue(self.store.set_done(task.id, TODAY, True))
        self.assertTrue(self.store.list_tasks(TODAY)[0].done)
        self.assertEqual(self.store.list_tasks(TODAY)[0].note, "讀到第 20 頁")
        tomorrow = self.store.list_tasks(TOMORROW)[0]
        self.assertFalse(tomorrow.done)
        self.assertEqual(tomorrow.note, "")
        self.store.db.close()
        self.store = DailyTasks(self.path)
        self.assertEqual(
            self.store.history(task.id),
            ("每天閱讀", [DailyEntry("2026-12-04", True, "讀到第 20 頁")]),
        )
        self.assertFalse(self.store.list_tasks(TOMORROW)[0].done)

    def test_toggle_and_note_changes_preserve_each_other(self):
        task = self.store.add("運動")
        self.store.set_done(task.id, TODAY, True)
        self.store.set_note(task.id, TODAY, "跑了 3 公里")
        self.assertTrue(self.store.list_tasks(TODAY)[0].done)
        self.store.set_done(task.id, TODAY, False)
        self.assertEqual(self.store.list_tasks(TODAY)[0].note, "跑了 3 公里")
        self.store.set_note(task.id, TODAY, "")
        self.assertEqual(self.store.list_tasks(TODAY)[0].note, "")
        self.assertFalse(self.store.list_tasks(TODAY)[0].done)

    def test_notes_are_independent_across_days(self):
        task = self.store.add("練琴")
        self.store.set_note(task.id, TODAY, "練第一段")
        self.store.today.return_value = TOMORROW
        self.store.set_note(task.id, TOMORROW, "練第二段")
        self.store.set_done(task.id, TOMORROW, True)
        self.assertEqual(self.store.list_tasks(TODAY)[0].note, "練第一段")
        self.assertEqual(
            [entry.day for entry in self.store.history(task.id)[1]], ["2026-12-05", "2026-12-04"]
        )

    def test_old_day_cannot_be_modified_after_midnight(self):
        task = self.store.add("運動")
        self.store.today.return_value = TOMORROW
        for operation in (
            lambda: self.store.set_done(task.id, TODAY, True),
            lambda: self.store.set_note(task.id, TODAY, "昨天"),
        ):
            with self.assertRaises(ValueError):
                operation()
        self.assertEqual(self.store.history(task.id)[1], [])

    def test_remove_stops_repeating_without_losing_notes(self):
        task = self.store.add("運動")
        self.store.set_note(task.id, TODAY, "慢跑")
        self.assertTrue(self.store.remove(task.id))
        self.assertFalse(self.store.remove(task.id))
        self.assertEqual(self.store.list_tasks(TODAY), [])
        self.assertFalse(self.store.set_done(task.id, TODAY, True))
        self.assertFalse(self.store.set_note(task.id, TODAY, "覆蓋"))
        self.assertEqual(self.store.history(task.id)[1][0].note, "慢跑")
        self.assertGreater(self.store.add("新任務").id, task.id)

    def test_validation_and_unknown_task(self):
        for text in ("", " ", "a" * 201, "一\n二", "一\x00二"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.store.add(text)
        task = self.store.add("閱讀")
        for text in ("a" * 301, "一\x00二"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.store.set_note(task.id, TODAY, text)
        self.assertTrue(self.store.set_note(task.id, TODAY, "第 1 章\n完成"))
        self.assertFalse(self.store.set_done(999, TODAY, True))
        self.assertFalse(self.store.set_note(999, TODAY, "進度"))
        self.assertIsNone(self.store.history(999))

    def test_taiwan_midnight_uses_utc_plus_eight(self):
        self.clock.stop()
        for instant, expected in (
            (datetime(2026, 12, 3, 15, 59, tzinfo=UTC), date(2026, 12, 3)),
            (datetime(2026, 12, 3, 16, 0, tzinfo=UTC), TODAY),
        ):
            with patch("personalecho.services.daily.datetime") as clock:
                clock.now.return_value = instant.astimezone(TAIPEI)
                self.assertEqual(self.store.today(), expected)
                clock.now.assert_called_once_with(TAIPEI)


class DailyCommandTests(unittest.IsolatedAsyncioTestCase):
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

    async def test_registration_and_permissions(self):
        group = self.bot.tree.get_command("daily")
        self.assertEqual(
            {command.name for command in group.commands},
            {"add", "list", "done", "note", "remove", "history", "progress", "reminder"},
        )
        self.assertEqual(group.to_dict(self.bot.tree)["contexts"], [1])
        self.assertFalse(group.get_command("note").parameters[1].required)
        self.assertTrue(await self.bot.tree.interaction_check(self.interaction))
        self.interaction.user.id = 456
        self.assertFalse(await self.bot.tree.interaction_check(self.interaction))
        self.interaction.user.id = 123
        self.interaction.channel = Mock(spec=discord.TextChannel)
        self.assertFalse(await self.bot.tree.interaction_check(self.interaction))

    async def test_commands_save_notes_complete_remove_and_history(self):
        await self.cog.add.callback(self.cog, self.interaction, "閱讀")
        task = self.cog.store.list_tasks(TODAY)[0]
        await self.cog.note.callback(self.cog, self.interaction, task.id, "讀到第 10 頁")
        await self.cog.done.callback(self.cog, self.interaction, task.id)
        self.assertEqual(self.cog.store.list_tasks(TODAY)[0].note, "讀到第 10 頁")
        self.assertTrue(self.cog.store.list_tasks(TODAY)[0].done)
        await self.cog.remove.callback(self.cog, self.interaction, task.id)
        self.assertEqual(self.cog.store.list_tasks(TODAY), [])
        await self.cog.history.callback(self.cog, self.interaction, task.id)
        text = card_text(self.interaction.followup.send.call_args.kwargs["view"])
        self.assertIn("2026-12-04", text)
        self.assertIn("讀到第 10 頁", text)
        for call in self.interaction.followup.send.call_args_list:
            assert_card(self, call.kwargs["view"])
            self.assertFalse(call.kwargs.get("ephemeral", False))

    async def test_empty_unknown_and_no_history_states(self):
        await self.cog.list_tasks.callback(self.cog, self.interaction)
        self.assertIn("還沒有", card_title(self.interaction.followup.send.call_args.kwargs["view"]))
        await self.cog.history.callback(self.cog, self.interaction, 999)
        self.assertIn("找不到", card_title(self.interaction.followup.send.call_args.kwargs["view"]))
        task = self.cog.store.add("閱讀")
        await self.cog.history.callback(self.cog, self.interaction, task.id)
        self.assertIn(
            "還沒有進度", card_title(self.interaction.followup.send.call_args.kwargs["view"])
        )

    async def test_note_can_be_cleared(self):
        task = self.cog.store.add("閱讀")
        await self.cog.note.callback(self.cog, self.interaction, task.id, "第 1 章")
        await self.cog.note.callback(self.cog, self.interaction, task.id)
        self.assertEqual(self.cog.store.list_tasks(TODAY)[0].note, "")
        self.assertIn("已清除", card_title(self.interaction.followup.send.call_args.kwargs["view"]))

    async def test_list_paginates_with_buttons_inside_card(self):
        for number in range(4):
            self.cog.store.add(f"每天任務 {number}")
        await self.cog.list_tasks.callback(self.cog, self.interaction)
        calls = self.interaction.followup.send.call_args_list
        self.assertEqual(len(calls), 2)
        for call in calls:
            view = call.kwargs["view"]
            assert_card(self, view)
            rows = [item for item in view.to_components()[0]["components"] if item["type"] == 1]
            self.assertTrue(rows)
            self.assertTrue(all(row["components"][0]["type"] == 2 for row in rows))
            view.stop()
        self.assertIn("第 2 / 2 頁", card_text(calls[1].kwargs["view"]))

    async def test_button_checks_and_unchecks_without_losing_note(self):
        task = self.cog.store.add("閱讀")
        self.cog.store.set_note(task.id, TODAY, "第 1 章")
        view = DailyListView(self.bot, self.cog.store, self.cog.store.list_tasks(TODAY), TODAY)
        check = next(item for item in view.walk_children() if isinstance(item, discord.ui.Button))
        await check.callback(self.interaction)
        self.assertTrue(self.cog.store.list_tasks(TODAY)[0].done)
        updated = self.interaction.edit_original_response.call_args.kwargs["view"]
        assert_card(self, updated)
        uncheck = next(
            item for item in updated.walk_children() if isinstance(item, discord.ui.Button)
        )
        self.assertIn("取消勾選", uncheck.label)
        await uncheck.callback(self.interaction)
        self.assertFalse(self.cog.store.list_tasks(TODAY)[0].done)
        self.assertEqual(self.cog.store.list_tasks(TODAY)[0].note, "第 1 章")
        self.interaction.edit_original_response.call_args.kwargs["view"].stop()

    async def test_old_card_and_repeated_click_cannot_change_next_day(self):
        task = self.cog.store.add("閱讀")
        view = DailyListView(self.bot, self.cog.store, [task], TODAY)
        self.cog.store.today.return_value = TOMORROW
        self.assertFalse(await view.interaction_check(self.interaction))
        check = next(item for item in view.walk_children() if isinstance(item, discord.ui.Button))
        with self.assertRaises(ValueError):
            await check.callback(self.interaction)
        self.assertFalse(self.cog.store.list_tasks(TOMORROW)[0].done)
        self.assertEqual(self.cog.store.history(task.id)[1], [])
        view.stop()

    async def test_other_users_and_timeout(self):
        task = self.cog.store.add("閱讀")
        view = DailyListView(self.bot, self.cog.store, [task], TODAY)
        self.interaction.user.id = 456
        self.assertFalse(await view.interaction_check(self.interaction))
        view.message = self.interaction.message
        await view.on_timeout()
        self.assertTrue(
            all(
                item.disabled
                for item in view.walk_children()
                if isinstance(item, discord.ui.Button)
            )
        )
        self.assertFalse(self.cog.store.list_tasks(TODAY)[0].done)
        view.message.delete.assert_awaited_once_with()
        view.stop()

    async def test_long_text_notes_and_history_fit_discord_limits(self):
        for _ in range(3):
            task = self.cog.store.add("*" * 200)
            self.cog.store.set_note(task.id, TODAY, "*" * 300)
        view = DailyListView(self.bot, self.cog.store, self.cog.store.list_tasks(TODAY), TODAY)
        assert_card(self, view)
        text, entries = self.cog.store.history(task.id)
        history = DailyHistoryView(self.bot, task.id, text, entries * 3, TODAY)
        assert_card(self, history)
        history.stop()
        view.stop()

    async def test_clear_preserves_daily_records(self):
        task = self.cog.store.add("閱讀")
        self.cog.store.set_note(task.id, TODAY, "第 1 章")
        self.cog.store.set_done(task.id, TODAY, True)
        before = self.cog.store.history(task.id)
        self.bot._connection.user = SimpleNamespace(id=999)

        async def empty_history(**kwargs):
            for item in ():
                yield item

        self.interaction.id = 1000
        self.interaction.original_response = AsyncMock(return_value=SimpleNamespace(id=1001))
        self.interaction.channel.history = empty_history
        self.interaction.channel.get_partial_message.return_value = SimpleNamespace(
            edit=AsyncMock(), delete=AsyncMock()
        )
        assistant = Assistant(self.bot)
        await assistant.clear.callback(assistant, self.interaction)
        self.assertEqual(self.cog.store.history(task.id), before)
