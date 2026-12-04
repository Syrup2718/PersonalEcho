import re
import sqlite3
from datetime import date
from pathlib import Path


class Reminders:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS daily_reminder (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                time TEXT NOT NULL,
                enabled INTEGER NOT NULL
            );
            INSERT OR IGNORE INTO daily_reminder VALUES (1, '20:00', 1);
            CREATE TABLE IF NOT EXISTS reminder_deliveries (
                kind TEXT NOT NULL, day TEXT NOT NULL, item TEXT NOT NULL,
                PRIMARY KEY (kind, day, item)
            );
        """)

    def daily_settings(self) -> tuple[str, bool]:
        time, enabled = self.db.execute(
            "SELECT time, enabled FROM daily_reminder WHERE id = 1"
        ).fetchone()
        return time, bool(enabled)

    def set_daily(self, time: str | None, enabled: bool | None) -> tuple[str, bool]:
        current_time, current_enabled = self.daily_settings()
        if time is not None and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", time):
            raise ValueError("提醒時間請用 24 小時制 HH:mm，例如 20:00。")
        with self.db:
            self.db.execute(
                "UPDATE daily_reminder SET time = ?, enabled = ? WHERE id = 1",
                (
                    time if time is not None else current_time,
                    current_enabled if enabled is None else enabled,
                ),
            )
        return self.daily_settings()

    def sent(self, kind: str, day: date, item: str = "digest") -> bool:
        return (
            self.db.execute(
                "SELECT 1 FROM reminder_deliveries WHERE kind = ? AND day = ? AND item = ?",
                (kind, day.isoformat(), item),
            ).fetchone()
            is not None
        )

    def mark_sent(self, kind: str, day: date, items: list[str]) -> None:
        with self.db:
            self.db.executemany(
                "INSERT OR IGNORE INTO reminder_deliveries VALUES (?, ?, ?)",
                [(kind, day.isoformat(), item) for item in items],
            )
