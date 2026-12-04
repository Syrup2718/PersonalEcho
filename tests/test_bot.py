import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord

from personalecho.bot import PersonalEcho
from personalecho.cogs.assistant import Assistant, get_response
from personalecho.config import load_config
from tests.helpers import card_text, card_title

OWNER_ID = 123456789012345678


class ConfigTests(unittest.TestCase):
    def test_env_path_uses_working_directory(self):
        with (
            patch("personalecho.config.load_dotenv") as load_env,
            patch.dict(
                "os.environ",
                {"DISCORD_BOT_TOKEN": "test-token", "DISCORD_OWNER_ID": str(OWNER_ID)},
                clear=True,
            ),
        ):
            load_config()
        load_env.assert_called_once_with(Path.cwd() / ".env")

    def load(self, token="test-token", owner_id=str(OWNER_ID), assistant_name=""):
        with (
            patch("personalecho.config.load_dotenv"),
            patch.dict(
                "os.environ",
                {
                    "DISCORD_BOT_TOKEN": token,
                    "DISCORD_OWNER_ID": owner_id,
                    "ASSISTANT_NAME": assistant_name,
                },
                clear=True,
            ),
        ):
            return load_config()

    def test_valid_config_and_hidden_token(self):
        config = self.load()
        self.assertEqual(config.owner_id, OWNER_ID)
        self.assertNotIn(config.token, repr(config))

    def test_assistant_name(self):
        self.assertEqual(self.load().assistant_name, "PersonalEcho")
        self.assertEqual(self.load(assistant_name="  小藍  ").assistant_name, "小藍")
        self.assertEqual(self.load(assistant_name="小助理🤖").assistant_name, "小助理🤖")
        for name in ("a" * 33, "小\n藍", "小\t藍", "小\x00藍"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.load(assistant_name=name)

    def test_invalid_config(self):
        for token in ("", " ", "your_bot_token_here"):
            with self.subTest(token=token), self.assertRaises(ValueError):
                self.load(token=token)
        for owner_id in (
            "",
            "your_discord_user_id_here",
            "abc",
            "0",
            "-1",
            "1.2",
            "１２３",
            str(2**64),
        ):
            with self.subTest(owner_id=owner_id), self.assertRaises(ValueError):
                self.load(owner_id=owner_id)


class BotTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot = PersonalEcho(OWNER_ID)
        self.cog = Assistant(self.bot)
        self.message = SimpleNamespace(
            author=SimpleNamespace(id=OWNER_ID, bot=False),
            channel=Mock(spec=discord.DMChannel),
            content="!ping",
        )
        self.message.channel.send = AsyncMock()

    async def asyncTearDown(self):
        await self.bot.close()

    async def test_owner_dm_receives_reply(self):
        await self.cog.on_message(self.message)
        self.message.channel.send.assert_awaited_once()
        self.assertIn(
            "我在！連線一切正常。",
            card_text(self.message.channel.send.call_args.kwargs["view"]),
            "我在！連線一切正常。",
        )

    async def test_replies_use_assistant_name(self):
        self.bot.assistant_name = "小藍"
        await self.cog.on_message(self.message)
        self.assertEqual(card_title(self.message.channel.send.call_args.kwargs["view"]), "小藍")

    async def test_other_users_bots_and_guilds_are_ignored(self):
        for author, channel in (
            (SimpleNamespace(id=OWNER_ID + 1, bot=False), self.message.channel),
            (SimpleNamespace(id=OWNER_ID, bot=True), self.message.channel),
            (self.message.author, Mock(spec=discord.TextChannel)),
            (self.message.author, Mock(spec=discord.GroupChannel)),
        ):
            with self.subTest(author=author, channel=type(channel)):
                channel.send = AsyncMock()
                await self.cog.on_message(
                    SimpleNamespace(author=author, channel=channel, content="!ping")
                )
                channel.send.assert_not_awaited()

    async def test_send_failure_is_handled_without_logging_content(self):
        self.message.content = "private-message-content"
        self.message.channel.send.side_effect = discord.HTTPException(
            SimpleNamespace(status=403, reason="Forbidden"), {"code": 50007, "message": "blocked"}
        )
        with self.assertLogs("personalecho.cogs.assistant", level="WARNING") as logs:
            await self.cog.on_message(self.message)
        self.assertNotIn(self.message.content, " ".join(logs.output))

    def test_only_dm_intent_and_no_mentions(self):
        self.assertEqual(self.bot.intents.value, discord.Intents(dm_messages=True).value)
        self.assertEqual(
            self.bot.allowed_mentions.to_dict(), discord.AllowedMentions.none().to_dict()
        )

    def test_responses(self):
        self.assertEqual(get_response("  !PING  "), "我在！連線一切正常。")
        self.assertIn("說明", get_response("!help"))
        self.assertNotIn("/help", get_response("!help"))
        for content in ("你好", "", "x" * 4000):
            self.assertIn("尚未接入 AI", get_response(content))


if __name__ == "__main__":
    unittest.main()
