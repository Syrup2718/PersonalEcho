import logging

import discord

from .bot import PersonalEcho
from .config import load_config


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    logger = logging.getLogger(__name__)
    try:
        config = load_config()
    except ValueError as error:
        logger.error("%s", error)
        return 1

    bot = PersonalEcho(config.owner_id, config.github_token, assistant_name=config.assistant_name)
    try:
        bot.run(config.token, log_handler=None)
    except discord.LoginFailure:
        logger.error("Discord 登入失敗，請檢查 DISCORD_BOT_TOKEN。")
        return 1
    except Exception as error:
        logger.error("Bot 啟動或連線失敗（%s），請檢查網路及 Discord 設定。", type(error).__name__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
