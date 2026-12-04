import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord

from personalecho.bot import PersonalEcho
from personalecho.cogs.daily import DailyCog
from personalecho.cogs.github import GitHubSubscriptions
from personalecho.cogs.reminders import RemindersCog
from personalecho.cogs.todo import TodoCog
from personalecho.services.daily import DailyTasks
from personalecho.services.reminders import Reminders
from personalecho.services.todos import Todos
from personalecho.views.assistant.help import HELP_PAGES, HelpView
from personalecho.views.assistant.welcome import WelcomeView
from personalecho.views.daily.list import DailyListView
from personalecho.views.daily.progress import DailyProgressView
from personalecho.views.daily.records import DailyRecordsView
from personalecho.views.github.cards import subscriptions_view
from personalecho.views.todo.list import TodoListView
from tests.helpers import assert_card, card_text

DAY = date(2026, 12, 4)


def button(view, label):
    return next(
        item
        for item in view.walk_children()
        if isinstance(item, discord.ui.Button) and item.label == label
    )


class ButtonWorkflowTests(unittest.IsolatedAsyncioTestCase):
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
        self.github = GitHubSubscriptions(self.bot)
        self.github.subscriptions = SimpleNamespace(
            add=AsyncMock(return_value=("owner/repo", True)),
            repos=Mock(return_value=[]),
            db=SimpleNamespace(close=Mock()),
        )
        for cog in (self.todo, self.daily, self.reminders, self.github):
            with patch.object(cog, "cog_load", new=AsyncMock()):
                await self.bot.add_cog(cog)
        self.clock = patch.object(self.daily.store, "today", return_value=DAY)
        self.clock.start()
        self.interaction = SimpleNamespace(
            user=SimpleNamespace(id=123),
            channel=Mock(spec=discord.DMChannel),
            message=SimpleNamespace(edit=AsyncMock(), delete=AsyncMock()),
            response=SimpleNamespace(
                defer=AsyncMock(),
                send_message=AsyncMock(),
                send_modal=AsyncMock(),
                edit_message=AsyncMock(),
                is_done=Mock(return_value=False),
            ),
            followup=SimpleNamespace(send=AsyncMock()),
            edit_original_response=AsyncMock(),
            original_response=AsyncMock(
                return_value=SimpleNamespace(edit=AsyncMock(), delete=AsyncMock())
            ),
        )

    async def asyncTearDown(self):
        self.clock.stop()
        await self.bot.close()
        self.temp.cleanup()

    async def test_add_todo_through_empty_card_form_and_validate_before_saving(self):
        await self.todo.list_tasks.callback(self.todo, self.interaction)
        view = self.interaction.followup.send.call_args.kwargs["view"]
        await button(view, "新增待辦").callback(self.interaction)
        modal = self.interaction.response.send_modal.call_args.args[0]
        self.assertTrue(all(isinstance(item, discord.ui.Label) for item in modal.children))
        modal.text._value = "交件"
        modal.due._value = "2026-02-30"
        with self.assertRaises(ValueError):
            await modal.on_submit(self.interaction)
        self.assertEqual(self.todo.store.list_tasks(), [])
        modal.due._value = "2026-12-10"
        await modal.on_submit(self.interaction)
        self.assertEqual(self.todo.store.list_tasks()[0].text, "交件")
        self.assertEqual(self.todo.store.list_tasks()[0].due, date(2026, 12, 10))
        view.stop()
        modal.stop()

    async def test_daily_add_note_and_rollover_protects_new_day(self):
        await self.daily.list_tasks.callback(self.daily, self.interaction)
        listing = self.interaction.followup.send.call_args.kwargs["view"]
        await button(listing, "新增任務").callback(self.interaction)
        modal = self.interaction.response.send_modal.call_args.args[0]
        modal.text._value = "閱讀"
        await modal.on_submit(self.interaction)
        task = self.daily.store.list_tasks(DAY)[0]
        self.daily.store.set_done(task.id, DAY, True)
        current = DailyListView(self.bot, self.daily.store, self.daily.store.list_tasks(DAY), DAY)
        await button(current, "備註").callback(self.interaction)
        note = self.interaction.response.send_modal.call_args.args[0]
        note.note._value = "讀到第二章\n整理重點"
        await note.on_submit(self.interaction)
        self.assertTrue(self.daily.store.list_tasks(DAY)[0].done)
        self.assertEqual(self.daily.store.list_tasks(DAY)[0].note, "讀到第二章\n整理重點")
        self.daily.store.today.return_value = date(2026, 12, 5)
        note.note._value = "昨天的表單"
        with self.assertRaises(ValueError):
            await note.on_submit(self.interaction)
        self.assertEqual(self.daily.store.list_tasks(date(2026, 12, 5))[0].note, "")
        listing.stop()
        current.stop()
        modal.stop()
        note.stop()

    async def test_github_form_and_permission_checks(self):
        view = subscriptions_view([], 0, self.bot)
        self.assertEqual(view.timeout, 180)
        self.interaction.user.id = 456
        await button(view, "新增訂閱").callback(self.interaction)
        self.interaction.response.send_modal.assert_not_awaited()
        self.interaction.user.id = 123
        await button(view, "新增訂閱").callback(self.interaction)
        modal = self.interaction.response.send_modal.call_args.args[0]
        self.interaction.user.id = 456
        self.assertFalse(await modal.interaction_check(self.interaction))
        self.interaction.user.id = 123
        self.assertTrue(await modal.interaction_check(self.interaction))
        modal.repo._value = "https://github.com/owner/repo"
        await modal.on_submit(self.interaction)
        self.github.subscriptions.add.assert_awaited_once_with("https://github.com/owner/repo")
        view.stop()
        modal.stop()

    async def test_stopped_daily_records_remain_selectable_with_pagination(self):
        for i in range(27):
            task = self.daily.store.add(f"任務{i}")
        self.daily.store.set_note(task.id, DAY, "保留的進度")
        self.daily.store.remove(task.id)
        view = DailyRecordsView(self.bot, self.daily.store.history_tasks())
        self.assertEqual(len(view.select.options), 25)
        await button(view, "下一頁").callback(self.interaction)
        second = self.interaction.response.edit_message.call_args.kwargs["view"]
        self.assertEqual(len(second.select.options), 2)
        stopped = next(option for option in second.select.options if option.value == str(task.id))
        self.assertIn("已停止", stopped.description)
        second.select._values = [str(task.id)]
        with patch.object(self.daily.history, "_callback", new=AsyncMock()) as callback:
            await second.choose(self.interaction)
            callback.assert_awaited_once_with(self.daily, self.interaction, task_id=task.id)
        assert_card(self, second)
        second.stop()

    async def test_daily_stop_button_and_main_controls_are_authorized(self):
        task = self.daily.store.add("閱讀")
        view = DailyListView(self.bot, self.daily.store, [task], DAY)
        self.interaction.user.id = 456
        await button(view, "停止").callback(self.interaction)
        self.assertEqual(len(self.daily.store.list_tasks(DAY)), 1)
        self.interaction.user.id = 123
        await button(view, "停止").callback(self.interaction)
        self.assertEqual(self.daily.store.list_tasks(DAY), [])
        self.assertEqual(self.daily.store.history(task.id)[0], "閱讀")
        view.stop()

    async def test_ui_templates_have_controls_without_command_instructions(self):
        for _ in range(6):
            self.todo.store.add("*" * 200, "2026-12-10")
        for _ in range(4):
            task = self.daily.store.add("*" * 200)
            self.daily.store.set_note(task.id, DAY, "*" * 300)
        views = [
            WelcomeView(self.bot),
            TodoListView(self.bot, self.todo.store, self.todo.store.list_tasks(), permanent=True),
            DailyListView(
                self.bot, self.daily.store, self.daily.store.list_tasks(DAY), DAY, permanent=True
            ),
            subscriptions_view(["owner/repo"] * 5, 0, self.bot),
            DailyProgressView(self.bot, self.daily.store, self.daily.store.progress()),
        ]
        views.extend(HelpView(self.bot, category) for category in HELP_PAGES)
        for view in views:
            assert_card(self, view)
            self.assertNotRegex(
                card_text(view), r"(?<![:/])/(?:todo|daily|github|help|clear)\b|!ping|!help"
            )
            view.stop()
        task = self.todo.store.add("/todo add 是我自己寫的內容")
        view = TodoListView(self.bot, self.todo.store, [task])
        self.assertIn(task.text, card_text(view))
        view.stop()
