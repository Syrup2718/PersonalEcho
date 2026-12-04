import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import AsyncMock, patch

from discord.ext import commands

from personalecho.bot import PersonalEcho


class ExtensionTests(unittest.IsolatedAsyncioTestCase):
    async def test_setup_reload_and_shutdown_preserve_data_and_close_resources(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch("personalecho.cogs.github.Path.cwd", return_value=Path(folder)):
                async with PersonalEcho(123) as bot:
                    self.assertIsInstance(bot, commands.Bot)

                    async def sync():
                        self.assertEqual(
                            {command.name for command in bot.tree.get_commands()},
                            {"help", "clear", "github"},
                        )
                        return []

                    with patch.object(
                        bot.tree, "sync", new=AsyncMock(side_effect=sync)
                    ) as synchronize:
                        await bot.setup_hook()
                        synchronize.assert_awaited_once()

                    assistant = bot.get_cog("Assistant")
                    github = bot.get_cog("GitHubSubscriptions")
                    self.assertIsInstance(assistant, commands.Cog)
                    self.assertIsInstance(github, commands.GroupCog)
                    self.assertEqual(
                        set(bot.extensions),
                        {"personalecho.cogs.assistant", "personalecho.cogs.github"},
                    )
                    self.assertIs(bot.tree.get_command("clear").binding, assistant)
                    self.assertIs(bot.tree.get_command("help").binding, assistant)
                    group = bot.tree.get_command("github")
                    self.assertIs(group.get_command("add").binding, github)
                    self.assertEqual(group.to_dict(bot.tree)["contexts"], [1])
                    self.assertIn(("on_message", assistant.on_message), assistant.get_listeners())
                    self.assertFalse(bot.chat_ready.is_set())

                    connection = github.subscriptions.db
                    with connection:
                        connection.execute(
                            "INSERT INTO subscriptions VALUES ('owner/repo', 100, 100)"
                        )
                        connection.execute("INSERT INTO delivered VALUES ('owner/repo', 42)")
                    session, polling = github.session, github.check_issues.get_task()
                    await bot.reload_extension("personalecho.cogs.github")
                    self.assertTrue(session.closed)
                    self.assertTrue(polling.done())
                    with self.assertRaises(sqlite3.ProgrammingError):
                        connection.execute("SELECT 1")

                    reloaded = bot.get_cog("GitHubSubscriptions")
                    self.assertIsNot(reloaded, github)
                    self.assertEqual(reloaded.subscriptions.repos(), ["owner/repo"])
                    self.assertEqual(
                        reloaded.subscriptions.db.execute("SELECT issue FROM delivered").fetchone()[
                            0
                        ],
                        42,
                    )
                    self.assertIs(
                        bot.tree.get_command("github").get_command("list").binding, reloaded
                    )
                    final_session = reloaded.session
                    final_polling = reloaded.check_issues.get_task()
                    startup = assistant.startup_task
                self.assertTrue(final_session.closed)
                self.assertTrue(final_polling.done())
                self.assertTrue(startup.done())
                self.assertEqual(dict(bot.extensions), {})
                self.assertIsNone(bot.tree.get_command("github"))
                self.assertIsNone(bot.tree.get_command("clear"))
                self.assertIsNone(bot.tree.get_command("help"))
                with closing(
                    sqlite3.connect(Path(folder) / "data" / "subscriptions.sqlite3")
                ) as saved:
                    self.assertEqual(
                        saved.execute("SELECT repo FROM subscriptions").fetchone()[0], "owner/repo"
                    )

    async def test_sync_failure_still_closes_loaded_extensions(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch("personalecho.cogs.github.Path.cwd", return_value=Path(folder)):
                async with PersonalEcho(123) as bot:
                    with patch.object(
                        bot.tree, "sync", side_effect=RuntimeError("sync unavailable")
                    ):
                        with self.assertRaises(RuntimeError):
                            await bot.setup_hook()
                    github = bot.get_cog("GitHubSubscriptions")
                    session = github.session
                    startup = bot.get_cog("Assistant").startup_task
                self.assertTrue(session.closed)
                self.assertTrue(startup.done())
