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
from personalecho.charts.daily import render_history
from personalecho.cogs.assistant import Assistant
from personalecho.cogs.daily import DailyCog
from personalecho.cogs.github import GitHubSubscriptions
from personalecho.cogs.todo import TodoCog
from personalecho.services.daily import DailyEntry
from personalecho.views.assistant.help import HELP_PAGES, HelpView
from personalecho.views.assistant.welcome import WelcomeView
from personalecho.views.daily.history import DailyHistoryView
from tests.helpers import assert_card, card_text

TODAY = date(2026, 12, 4)


class NavigationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.bot = PersonalEcho(123)
        self.assistant = Assistant(self.bot)
        with patch.object(self.assistant, "cog_load", new=AsyncMock()):
            await self.bot.add_cog(self.assistant)
        with patch("personalecho.cogs.daily.Path.cwd", return_value=Path(self.temp.name)):
            await self.bot.add_cog(DailyCog(self.bot))
            await self.bot.add_cog(TodoCog(self.bot))
        github = GitHubSubscriptions(self.bot)
        with patch.object(github, "cog_load", new=AsyncMock()):
            await self.bot.add_cog(github)
        self.interaction = SimpleNamespace(
            user=SimpleNamespace(id=123),
            channel=Mock(spec=discord.DMChannel),
            message=SimpleNamespace(edit=AsyncMock(), delete=AsyncMock()),
            response=SimpleNamespace(
                defer=AsyncMock(), send_message=AsyncMock(), edit_message=AsyncMock()
            ),
            followup=SimpleNamespace(send=AsyncMock()),
            original_response=AsyncMock(
                return_value=SimpleNamespace(edit=AsyncMock(), delete=AsyncMock())
            ),
            edit_original_response=AsyncMock(),
        )

    async def asyncTearDown(self):
        await self.bot.close()
        self.temp.cleanup()

    async def test_welcome_buttons_dispatch_existing_commands_and_check_permissions(self):
        view = WelcomeView(self.bot)
        assert_card(self, view)
        self.assertTrue(view.is_persistent())
        commands = [
            self.bot.tree.get_command("todo").get_command("list"),
            self.bot.tree.get_command("daily").get_command("list"),
            self.bot.tree.get_command("daily").get_command("progress"),
            self.bot.tree.get_command("help"),
            self.bot.tree.get_command("github").get_command("list"),
            self.bot.tree.get_command("clear"),
        ]
        buttons = [item for item in view.walk_children() if isinstance(item, discord.ui.Button)]
        for command, button in zip(commands, buttons, strict=True):
            with patch.object(command, "_callback", new=AsyncMock()) as callback:
                await button.callback(self.interaction)
                callback.assert_awaited_once_with(command.binding, self.interaction)
        self.interaction.user.id = 456
        self.assertFalse(await view.interaction_check(self.interaction))
        self.interaction.user.id = 123
        self.interaction.channel = Mock(spec=discord.TextChannel)
        self.assertFalse(await view.interaction_check(self.interaction))
        self.interaction.channel = Mock(spec=discord.DMChannel)
        self.assertTrue(await view.interaction_check(self.interaction))
        with self.assertRaises(ValueError):
            await view.open_feature(self.interaction, group="missing", name="list")
        view.stop()

    async def test_help_selection_updates_same_card_and_times_out(self):
        view = HelpView(self.bot)
        assert_card(self, view)
        for category, (_, _, commands) in HELP_PAGES.items():
            view.select._values = [category]
            await view.choose(self.interaction)
            replacement = self.interaction.response.edit_message.call_args.kwargs["view"]
            assert_card(self, replacement)
            self.assertIn(commands, card_text(replacement))
            view = replacement
        self.interaction.user.id = 456
        self.assertFalse(await view.interaction_check(self.interaction))
        await view.on_timeout()
        self.assertTrue(view.select.disabled)
        self.interaction.message.delete.assert_awaited_once_with()
        view.stop()

    async def test_history_months_notes_and_attachment_replacement(self):
        entries = [DailyEntry(f"2026-12-0{i}", i % 2 == 0, f"進度 {i}") for i in range(1, 5)]
        entries.append(DailyEntry("2025-11-03", True, "舊資料"))
        view = DailyHistoryView(self.bot, 1, "閱讀", entries, TODAY)
        assert_card(self, view)
        self.assertIn("2026-12-04", card_text(view))
        self.assertNotIn("2026-12-01", card_text(view))
        with patch("personalecho.views.daily.history.render_history", return_value=b"png"):
            next_notes = next(
                item
                for item in view.walk_children()
                if isinstance(item, discord.ui.Button) and item.label == "下一頁備註"
            )
            await next_notes.callback(self.interaction)
            updated = self.interaction.edit_original_response.call_args.kwargs
            self.assertEqual(len(updated["attachments"]), 1)
            self.assertEqual(updated["attachments"][0].filename, "daily-history.png")
            replacement = updated["view"]
            self.assertIn("2026-12-01", card_text(replacement))
            self.assertNotIn("2026-12-04", card_text(replacement))
            previous = next(
                item
                for item in replacement.walk_children()
                if isinstance(item, discord.ui.Button) and item.label == "較早月份"
            )
            await previous.callback(self.interaction)
            older = self.interaction.edit_original_response.call_args.kwargs["view"]
            assert_card(self, older)
            self.assertEqual(older.month, date(2025, 11, 1))
            self.assertIn("舊資料", card_text(older))
            self.assertEqual(older.offset, 0)
        self.assertTrue(view.is_finished())
        self.assertTrue(replacement.is_finished())
        self.interaction.user.id = 456
        self.assertFalse(await older.interaction_check(self.interaction))
        await older.on_timeout()
        self.assertTrue(
            all(
                item.disabled
                for item in older.walk_children()
                if isinstance(item, discord.ui.Button)
            )
        )
        older.stop()

    async def test_failed_history_edit_keeps_original_available(self):
        view = DailyHistoryView(self.bot, 1, "閱讀", [DailyEntry("2026-11-30", True, "")], TODAY)
        self.interaction.edit_original_response.side_effect = RuntimeError("offline")
        with patch("personalecho.views.daily.history.render_history", return_value=b"png"):
            with self.assertRaises(RuntimeError):
                await view.navigate(self.interaction, month=date(2026, 11, 1), offset=0)
        self.assertFalse(view.closed)
        self.assertTrue(
            self.interaction.edit_original_response.call_args.kwargs["view"].is_finished()
        )
        view.stop()

    async def test_history_notes_stay_within_limits(self):
        entries = [DailyEntry(f"2026-12-0{i}", True, "*" * 300) for i in range(1, 5)]
        view = DailyHistoryView(self.bot, 1, "*" * 200, entries, TODAY)
        assert_card(self, view)
        view.stop()


class HistoryChartTests(unittest.TestCase):
    def test_recorded_false_true_and_missing_days_are_distinct(self):
        with patch("personalecho.charts.daily.render_progress", return_value=b"png") as draw:
            render_history(
                {"2024-02-01": True, "2024-02-02": False}, date(2024, 2, 1), date(2024, 2, 29)
            )
        report = draw.call_args.args[0]
        self.assertEqual(len(report.days), 29)
        self.assertEqual(
            [(d.completed, d.total) for d in report.days[:3]], [(1, 1), (0, 1), (0, 0)]
        )
        self.assertTrue(draw.call_args.kwargs["history"])

    def test_history_png_renders_empty_and_recorded_months(self):
        for states in ({}, {"2026-12-01": True, "2026-12-02": False}):
            png = render_history(states, TODAY.replace(day=1), TODAY)
            with Image.open(BytesIO(png)) as image:
                self.assertEqual(image.width, 1200)
                image.verify()
