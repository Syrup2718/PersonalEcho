import calendar
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

TAIPEI = timezone(timedelta(hours=8), "Asia/Taipei")


@dataclass(frozen=True)
class DailyTask:
    id: int
    text: str
    done: bool
    note: str


@dataclass(frozen=True)
class DailyEntry:
    day: str
    done: bool
    note: str


@dataclass(frozen=True)
class ProgressDay:
    day: date
    completed: int
    total: int


@dataclass(frozen=True)
class DailyProgress:
    period: str
    today: date
    start: date
    end: date
    tracked_from: date | None
    days: tuple[ProgressDay, ...]

    @property
    def completed(self) -> int:
        return sum(day.completed for day in self.days)

    @property
    def total(self) -> int:
        return sum(day.total for day in self.days)

    @property
    def rate(self) -> float:
        return self.completed / self.total if self.total else 0


class DailyTasks:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS daily_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
                created_day TEXT,
                retired_day TEXT
            );
            CREATE TABLE IF NOT EXISTS daily_entries (
                task_id INTEGER NOT NULL REFERENCES daily_tasks(id),
                day TEXT NOT NULL,
                done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1)),
                note TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (task_id, day)
            );
        """)
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(daily_tasks)")}
        if "created_day" not in columns:
            with self.db:
                self.db.execute("BEGIN")
                self.db.execute("ALTER TABLE daily_tasks ADD COLUMN created_day TEXT")
                self.db.execute("ALTER TABLE daily_tasks ADD COLUMN retired_day TEXT")
                # 舊版沒有起訖日期，只從升級當日統計仍啟用的任務，保留原始歷史。
                self.db.execute(
                    "UPDATE daily_tasks SET created_day = ? WHERE active = 1",
                    (self.today().isoformat(),),
                )

    def today(self) -> date:
        return datetime.now(TAIPEI).date()

    def add(self, text: str) -> DailyTask:
        text = text.strip()
        if not text or len(text) > 200 or not text.isprintable():
            raise ValueError("任務請寫 1～200 個字元，先不要換行喔。")
        with self.db:
            result = self.db.execute(
                "INSERT INTO daily_tasks (text, created_day) VALUES (?, ?)",
                (text, self.today().isoformat()),
            )
        return DailyTask(result.lastrowid, text, False, "")

    def list_tasks(self, day: date) -> list[DailyTask]:
        return [
            DailyTask(task_id, text, bool(done), note)
            for task_id, text, done, note in self.db.execute(
                "SELECT t.id, t.text, COALESCE(e.done, 0), COALESCE(e.note, '') "
                "FROM daily_tasks t LEFT JOIN daily_entries e ON t.id = e.task_id AND e.day = ? "
                "WHERE t.active = 1 ORDER BY t.id",
                (day.isoformat(),),
            )
        ]

    def set_done(self, task_id: int, day: date, done: bool) -> bool:
        if day != self.today():
            raise ValueError("已經換日囉！請回到主畫面，再記錄今天的進度。")
        with self.db:
            result = self.db.execute(
                "INSERT INTO daily_entries (task_id, day, done) "
                "SELECT id, ?, ? FROM daily_tasks WHERE id = ? AND active = 1 "
                "ON CONFLICT (task_id, day) DO UPDATE SET done = excluded.done",
                (day.isoformat(), int(done), task_id),
            )
        return result.rowcount > 0

    def set_note(self, task_id: int, day: date, text: str) -> bool:
        if day != self.today():
            raise ValueError("已經換日囉！請回到主畫面，再記錄今天的進度。")
        text = text.strip()
        if len(text) > 300 or any(not char.isprintable() and char != "\n" for char in text):
            raise ValueError("備註最多 300 個字元，不接受控制字元喔。")
        with self.db:
            result = self.db.execute(
                "INSERT INTO daily_entries (task_id, day, note) "
                "SELECT id, ?, ? FROM daily_tasks WHERE id = ? AND active = 1 "
                "ON CONFLICT (task_id, day) DO UPDATE SET note = excluded.note",
                (day.isoformat(), text, task_id),
            )
        return result.rowcount > 0

    def remove(self, task_id: int) -> bool:
        with self.db:
            result = self.db.execute(
                "UPDATE daily_tasks SET active = 0, retired_day = ? WHERE id = ? AND active = 1",
                (self.today().isoformat(), task_id),
            )
        return result.rowcount > 0

    def history(self, task_id: int) -> tuple[str, list[DailyEntry]] | None:
        task = self.db.execute("SELECT text FROM daily_tasks WHERE id = ?", (task_id,)).fetchone()
        if task is None:
            return None
        entries = [
            DailyEntry(day, bool(done), note)
            for day, done, note in self.db.execute(
                "SELECT day, done, note FROM daily_entries WHERE task_id = ? ORDER BY day DESC",
                (task_id,),
            )
        ]
        return task[0], entries

    def history_tasks(self) -> list[tuple[int, str, bool]]:
        return [
            (task_id, text, bool(active))
            for task_id, text, active in self.db.execute(
                "SELECT id, text, active FROM daily_tasks ORDER BY active DESC, id"
            )
        ]

    def progress(self, period: str = "week") -> DailyProgress:
        today = self.today()
        if period == "week":
            start = today - timedelta(days=today.weekday())
            end = start + timedelta(days=6)
        elif period == "month":
            start = today.replace(day=1)
            end = today.replace(day=calendar.monthrange(today.year, today.month)[1])
        else:
            raise ValueError("請選擇本週或本月。")
        tasks = list(
            self.db.execute(
                "SELECT id, created_day, retired_day FROM daily_tasks WHERE created_day IS NOT NULL"
            )
        )
        completed = set(
            self.db.execute(
                "SELECT task_id, day FROM daily_entries WHERE done = 1 AND day BETWEEN ? AND ?",
                (start.isoformat(), min(today, end).isoformat()),
            )
        )
        days = []
        for offset in range((end - start).days + 1):
            day = start + timedelta(days=offset)
            eligible = [
                task_id
                for task_id, created, retired in tasks
                if day <= today
                and created <= day.isoformat()
                and (retired is None or day.isoformat() <= retired)
            ]
            days.append(
                ProgressDay(
                    day,
                    sum((task_id, day.isoformat()) in completed for task_id in eligible),
                    len(eligible),
                )
            )
        tracked_from = min((date.fromisoformat(created) for _, created, _ in tasks), default=None)
        return DailyProgress(period, today, start, end, tracked_from, tuple(days))
