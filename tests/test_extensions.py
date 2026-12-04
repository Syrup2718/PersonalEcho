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
                            {"help", "clear", "github", "todo", "daily"},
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
                        {
                            "personalecho.cogs.assistant",
                            "personalecho.cogs.github",
                            "personalecho.cogs.todo",
                            "personalecho.cogs.daily",
                            "personalecho.cogs.reminders",
                        },
                    )
                    self.assertIs(bot.tree.get_command("clear").binding, assistant)
                    self.assertIs(bot.tree.get_command("help").binding, assistant)
                    group = bot.tree.get_command("github")
                    self.assertIs(group.get_command("add").binding, github)
                    self.assertEqual(group.to_dict(bot.tree)["contexts"], [1])
                    self.assertIn(("on_message", assistant.on_message), assistant.get_listeners())
                    self.assertFalse(bot.chat_ready.is_set())
                    todos = bot.get_cog("TodoCog")
                    task = todos.store.add("重啟後繼續做")
                    todos.store.complete(task.id)
                    todo_connection = todos.store.db
                    await bot.reload_extension("personalecho.cogs.todo")
                    with self.assertRaises(sqlite3.ProgrammingError):
                        todo_connection.execute("SELECT 1")
                    reloaded_todos = bot.get_cog("TodoCog")
                    self.assertEqual(reloaded_todos.store.list_tasks()[0].text, task.text)
                    self.assertTrue(reloaded_todos.store.list_tasks()[0].done)
                    final_todo_connection = reloaded_todos.store.db
                    daily = bot.get_cog("DailyCog")
                    daily_task = daily.store.add("每天閱讀")
                    day = daily.store.today()
                    daily.store.set_note(daily_task.id, day, "第 10 頁")
                    daily.store.set_done(daily_task.id, day, True)
                    daily_connection = daily.store.db
                    await bot.reload_extension("personalecho.cogs.daily")
                    with self.assertRaises(sqlite3.ProgrammingError):
                        daily_connection.execute("SELECT 1")
                    reloaded_daily = bot.get_cog("DailyCog")
                    self.assertEqual(reloaded_daily.store.list_tasks(day)[0].note, "第 10 頁")
                    self.assertTrue(reloaded_daily.store.list_tasks(day)[0].done)
                    final_daily_connection = reloaded_daily.store.db

                    reminders = bot.get_cog("RemindersCog")
                    reminders.store.set_daily("21:30", False)
                    reminder_connection = reminders.store.db
                    reminder_polling = reminders.check_reminders.get_task()
                    await bot.reload_extension("personalecho.cogs.reminders")
                    self.assertTrue(reminder_polling.done())
                    with self.assertRaises(sqlite3.ProgrammingError):
                        reminder_connection.execute("SELECT 1")
                    reloaded_reminders = bot.get_cog("RemindersCog")
                    self.assertEqual(reloaded_reminders.store.daily_settings(), ("21:30", False))
                    final_reminder_connection = reloaded_reminders.store.db
                    final_reminder_polling = reloaded_reminders.check_reminders.get_task()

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
                self.assertTrue(final_reminder_polling.done())
                with self.assertRaises(sqlite3.ProgrammingError):
                    final_reminder_connection.execute("SELECT 1")
                self.assertEqual(dict(bot.extensions), {})
                self.assertIsNone(bot.tree.get_command("github"))
                self.assertIsNone(bot.tree.get_command("clear"))
                self.assertIsNone(bot.tree.get_command("help"))
                self.assertIsNone(bot.tree.get_command("todo"))
                self.assertIsNone(bot.tree.get_command("daily"))
                with self.assertRaises(sqlite3.ProgrammingError):
                    final_daily_connection.execute("SELECT 1")
                with self.assertRaises(sqlite3.ProgrammingError):
                    final_todo_connection.execute("SELECT 1")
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
