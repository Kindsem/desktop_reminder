import sqlite3
from contextlib import closing
from datetime import datetime, timedelta


WAITING = "Ожидает"
DONE = "Готово"
OVERDUE = "Просрочено"
CANCELLED = "Отменено"
STATUSES = (WAITING, DONE, OVERDUE, CANCELLED)
REPEAT_OPTIONS = {None: "Без повтора", 1: "Ежедневно", 7: "Еженедельно"}


class ReminderDatabase:
    def __init__(self, path):
        self.path = path
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS reminder_series (
                    id INTEGER PRIMARY KEY,
                    interval_days INTEGER NOT NULL CHECK (interval_days IN (1, 7)),
                    first_due TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1
                )
            """)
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
            columns = connection.execute("PRAGMA table_info(reminders)").fetchall()
            if not any(column["name"] == "series_id" for column in columns):
                connection.execute(
                    "ALTER TABLE reminders ADD COLUMN series_id INTEGER REFERENCES reminder_series(id)"
                )
            connection.execute("""
                CREATE INDEX IF NOT EXISTS reminders_status_due
                ON reminders (status, due_at)
            """)
            connection.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS reminders_one_waiting_per_series
                ON reminders (series_id) WHERE status = 'Ожидает' AND series_id IS NOT NULL
            """)

    def connect(self):
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def add(self, title, description, due_at, interval_days=None):
        with closing(self.connect()) as connection, connection:
            series_id = None
            if interval_days is not None:
                cursor = connection.execute(
                    "INSERT INTO reminder_series (interval_days, first_due) VALUES (?, ?)",
                    (interval_days, due_at.isoformat()),
                )
                series_id = cursor.lastrowid
            return self.insert_occurrence(connection, title, description, due_at, series_id)

    @staticmethod
    def insert_occurrence(connection, title, description, due_at, series_id):
        cursor = connection.execute(
            """INSERT INTO reminders (title, description, due_at, status, created_at, series_id)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (title, description, int(due_at.timestamp()), WAITING,
             int(datetime.now().timestamp()), series_id),
        )
        return cursor.lastrowid

    def snapshot(self):
        with closing(self.connect()) as connection:
            return connection.execute(
                """SELECT reminders.*, reminder_series.interval_days,
                          reminder_series.active AS series_active
                   FROM reminders LEFT JOIN reminder_series ON reminders.series_id = reminder_series.id
                   ORDER BY reminders.due_at, reminders.id"""
            ).fetchall()

    def set_status(self, reminder_id, status):
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            row = self.get_occurrence(connection, reminder_id)
            connection.execute(
                "UPDATE reminders SET status = ? WHERE id = ?", (status, reminder_id)
            )
            if row is not None and row["status"] == WAITING and status != WAITING:
                self.schedule_next(connection, row, datetime.now())

    def delete(self, reminder_id):
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            row = self.get_occurrence(connection, reminder_id)
            if row is not None and row["series_id"] is not None and row["status"] == WAITING:
                connection.execute(
                    "UPDATE reminders SET status = ? WHERE id = ?", (CANCELLED, reminder_id)
                )
                self.schedule_next(connection, row, datetime.now())
            connection.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))

    @staticmethod
    def get_occurrence(connection, reminder_id):
        return connection.execute(
            "SELECT * FROM reminders WHERE id = ?", (reminder_id,)
        ).fetchone()

    def stop_series(self, series_id):
        with closing(self.connect()) as connection, connection:
            connection.execute("UPDATE reminder_series SET active = 0 WHERE id = ?", (series_id,))
            connection.execute(
                "UPDATE reminders SET status = ? WHERE series_id = ? AND status = ?",
                (CANCELLED, series_id, WAITING),
            )

    def due_reminders(self, now):
        with closing(self.connect()) as connection:
            return connection.execute(
                """SELECT * FROM reminders WHERE status = ? AND due_at <= ?
                   ORDER BY due_at, id""",
                (WAITING, int(now.timestamp())),
            ).fetchall()

    def mark_delivered(self, reminders):
        with closing(self.connect()) as connection, connection:
            now = datetime.now()
            for row in reminders:
                updated = connection.execute(
                    """UPDATE reminders SET status = ?
                       WHERE id = ? AND status = ? AND due_at = ? AND created_at = ?
                         AND series_id IS ?""",
                    (DONE, row["id"], WAITING, row["due_at"], row["created_at"], row["series_id"]),
                )
                if updated.rowcount:
                    self.schedule_next(connection, row, now)

    def mark_overdue_on_startup(self, started_at):
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            cutoff = int(started_at.timestamp())
            recurring = connection.execute(
                """SELECT * FROM reminders
                   WHERE status = ? AND due_at <= ? AND series_id IS NOT NULL""",
                (WAITING, cutoff),
            ).fetchall()
            connection.execute(
                "UPDATE reminders SET status = ? WHERE status = ? AND due_at <= ?",
                (OVERDUE, WAITING, cutoff),
            )
            for row in recurring:
                self.schedule_next(connection, row, started_at)

    def schedule_next(self, connection, reminder, now):
        if reminder["series_id"] is None:
            return
        series = connection.execute(
            "SELECT * FROM reminder_series WHERE id = ? AND active = 1",
            (reminder["series_id"],),
        ).fetchone()
        if series is None:
            return

        first_due = datetime.fromisoformat(series["first_due"])
        cutoff = max(now, datetime.fromtimestamp(reminder["due_at"]))
        interval = timedelta(days=series["interval_days"])
        # Считаем от первого срока, чтобы сохранить местное время и день недели.
        next_due = first_due + ((cutoff - first_due) // interval + 1) * interval
        self.insert_occurrence(
            connection, reminder["title"], reminder["description"], next_due, series["id"]
        )
