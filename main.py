import sqlite3
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox

from database import ReminderDatabase
from gui import ReminderWindow


DATABASE_PATH = Path(__file__).resolve().with_name("reminders.db")


def main(database_path=DATABASE_PATH):
    started_at = datetime.now()
    root = tk.Tk()
    root.withdraw()
    try:
        database = ReminderDatabase(database_path)
        database.mark_overdue_on_startup(started_at)
    except sqlite3.Error as error:
        messagebox.showerror("Ошибка базы данных", f"Не удалось открыть базу.\n{error}", parent=root)
        root.destroy()
        return
    ReminderWindow(root, database)
    root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()
