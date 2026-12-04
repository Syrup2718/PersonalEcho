import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    token: str = field(repr=False)
    owner_id: int
    github_token: str = field(default="", repr=False)


def load_config() -> Config:
    load_dotenv(Path.cwd() / ".env")
    token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    owner_id = os.environ.get("DISCORD_OWNER_ID", "").strip()
    if not token or token == "your_bot_token_here":
        raise ValueError("請在 .env 設定 DISCORD_BOT_TOKEN。")
    if not owner_id.isascii() or not owner_id.isdecimal() or not 0 < int(owner_id) < 2**64:
        raise ValueError("請在 .env 設定有效的 DISCORD_OWNER_ID（你的 Discord 使用者 ID）。")
    return Config(token=token, owner_id=int(owner_id), github_token=os.environ.get("GITHUB_TOKEN", "").strip())
