import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    token: str = field(repr=False)
    owner_id: int
    github_token: str = field(default="", repr=False)
    assistant_name: str = "PersonalEcho"


def load_config() -> Config:
    load_dotenv(Path.cwd() / ".env")
    token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    owner_id = os.environ.get("DISCORD_OWNER_ID", "").strip()
    if not token or token == "your_bot_token_here":
        raise ValueError("請在 .env 設定 DISCORD_BOT_TOKEN。")
    if not owner_id.isascii() or not owner_id.isdecimal() or not 0 < int(owner_id) < 2**64:
        raise ValueError("請在 .env 設定有效的 DISCORD_OWNER_ID（你的 Discord 使用者 ID）。")
    assistant_name = os.environ.get("ASSISTANT_NAME", "").strip() or "PersonalEcho"
    if len(assistant_name) > 32 or not assistant_name.isprintable():
        raise ValueError("ASSISTANT_NAME 請使用 1～32 個可顯示字元，不可換行。")
    return Config(
        token=token,
        owner_id=int(owner_id),
        github_token=os.environ.get("GITHUB_TOKEN", "").strip(),
        assistant_name=assistant_name,
    )
