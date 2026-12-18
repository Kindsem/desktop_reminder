import sqlite3
from contextlib import closing
from datetime import datetime


WAITING = "Ожидает"
DONE = "Готово"
OVERDUE = "Просрочено"
CANCELLED = "Отменено"
STATUSES = (WAITING, DONE, OVERDUE, CANCELLED)


class ReminderDatabase:
    def __init__(self, path):
        self.path = path
        with closing(self.connect()) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    due_at INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS reminders_status_due
                ON reminders (status, due_at)
            """)

    def connect(self):
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def add(self, title, description, due_at):
        with closing(self.connect()) as connection, connection:
            cursor = connection.execute(
                """INSERT INTO reminders (title, description, due_at, status, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (title, description, int(due_at.timestamp()), WAITING,
                 int(datetime.now().timestamp())),
            )
            return cursor.lastrowid

    def snapshot(self):
        with closing(self.connect()) as connection:
            return connection.execute(
                "SELECT * FROM reminders ORDER BY due_at, id"
            ).fetchall()

    def set_status(self, reminder_id, status):
        with closing(self.connect()) as connection, connection:
            connection.execute(
                "UPDATE reminders SET status = ? WHERE id = ?", (status, reminder_id)
            )

    def delete(self, reminder_id):
        with closing(self.connect()) as connection, connection:
            connection.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))

    def due_reminders(self, now):
        with closing(self.connect()) as connection:
            return connection.execute(
                """SELECT * FROM reminders WHERE status = ? AND due_at <= ?
                   ORDER BY due_at, id""",
                (WAITING, int(now.timestamp())),
            ).fetchall()

    def mark_delivered(self, reminders):
        with closing(self.connect()) as connection, connection:
            connection.executemany(
                """UPDATE reminders SET status = ?
                   WHERE id = ? AND status = ? AND due_at = ? AND created_at = ?""",
                ((DONE, row["id"], WAITING, row["due_at"], row["created_at"])
                 for row in reminders),
            )

    def mark_overdue_on_startup(self, started_at):
        with closing(self.connect()) as connection, connection:
            connection.execute(
                "UPDATE reminders SET status = ? WHERE status = ? AND due_at <= ?",
                (OVERDUE, WAITING, int(started_at.timestamp())),
            )
