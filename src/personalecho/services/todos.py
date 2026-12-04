import sqlite3
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Todo:
    id: int
    text: str
    done: bool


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

    def add(self, text: str) -> Todo:
        text = text.strip()
        if not text or len(text) > 200 or not text.isprintable():
            raise ValueError("待辦請寫 1～200 個字元，先不要換行喔。")
        with self.db:
            result = self.db.execute("INSERT INTO todos (text) VALUES (?)", (text,))
        return Todo(result.lastrowid, text, False)

    def list_tasks(self) -> list[Todo]:
        return [
            Todo(task_id, text, bool(done))
            for task_id, text, done in self.db.execute(
                "SELECT id, text, done FROM todos ORDER BY done, id"
            )
        ]

    def complete(self, task_id: int) -> bool:
        with self.db:
            result = self.db.execute("UPDATE todos SET done = 1 WHERE id = ?", (task_id,))
        return result.rowcount > 0

    def remove(self, task_id: int) -> bool:
        with self.db:
            result = self.db.execute("DELETE FROM todos WHERE id = ?", (task_id,))
        return result.rowcount > 0
