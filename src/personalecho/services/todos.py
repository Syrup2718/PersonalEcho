import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path


@dataclass(frozen=True)
class Todo:
    id: int
    text: str
    done: bool
    due: date | None = None


def parse_due(value: str | None) -> date | None:
    if value is None:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError("截止日請用 YYYY-MM-DD，例如 2026-12-05。") from None
    if parsed.isoformat() != value:
        raise ValueError("截止日請用 YYYY-MM-DD，例如 2026-12-05。")
    return parsed


class Todos:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS todos ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "text TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1)))"
        )
        self.db.commit()
        if "due" not in {row[1] for row in self.db.execute("PRAGMA table_info(todos)")}:
            with self.db:
                self.db.execute("ALTER TABLE todos ADD COLUMN due TEXT")

    def add(self, text: str, due: str | None = None) -> Todo:
        text = text.strip()
        if not text or len(text) > 200 or not text.isprintable():
            raise ValueError("待辦請寫 1～200 個字元，先不要換行喔。")
        deadline = parse_due(due)
        with self.db:
            result = self.db.execute("INSERT INTO todos (text, due) VALUES (?, ?)", (text, due))
        return Todo(result.lastrowid, text, False, deadline)

    def list_tasks(self) -> list[Todo]:
        return [
            Todo(task_id, text, bool(done), date.fromisoformat(due) if due else None)
            for task_id, text, done, due in self.db.execute(
                "SELECT id, text, done, due FROM todos ORDER BY done, due IS NULL, due, id"
            )
        ]

    def set_due(self, task_id: int, due: str | None) -> bool:
        parse_due(due)
        with self.db:
            result = self.db.execute("UPDATE todos SET due = ? WHERE id = ?", (due, task_id))
        return result.rowcount > 0

    def complete(self, task_id: int) -> bool:
        with self.db:
            result = self.db.execute("UPDATE todos SET done = 1 WHERE id = ?", (task_id,))
        return result.rowcount > 0

    def remove(self, task_id: int) -> bool:
        with self.db:
            result = self.db.execute("DELETE FROM todos WHERE id = ?", (task_id,))
        return result.rowcount > 0
