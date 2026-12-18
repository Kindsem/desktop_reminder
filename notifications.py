import sqlite3
import tkinter as tk
from datetime import datetime
from tkinter import ttk


class NotificationManager:
    def __init__(self, root, database, on_change):
        self.root = root
        self.database = database
        self.on_change = on_change
        self.timer = None
        self.popup = None
        self.test_popup = None
        self.pending = []

    def start(self):
        self.timer = self.root.after(1000, self.poll)

    def stop(self):
        self.root.after_cancel(self.timer)

    def poll(self):
        try:
            due = self.database.mark_due(datetime.now())
            if due:
                self.notify([(row["title"], row["description"]) for row in due])
                self.on_change()
        except sqlite3.Error:
            # Временная блокировка базы не должна останавливать проверку сроков.
            pass
        finally:
            self.start()

    def notify(self, entries):
        self.pending.extend(entries)
        if self.popup is None:
            self.show_pending()

    def show_pending(self):
        entries, self.pending = self.pending, []
        self.popup = self.show_popup(entries, "Напоминание", self.finish_pending)

    def show_test(self):
        if self.test_popup is not None:
            self.test_popup()
        self.test_popup = self.show_popup(
            [("Тест", "Это тестовое уведомление")], "Тест", self.finish_test
        )

    def show_popup(self, entries, title, on_close):
        popup = tk.Toplevel(self.root)
        popup.title(title)
        # Независимое окно остаётся видимым при свёрнутом главном окне.
        popup.attributes("-topmost", True)
        frame = ttk.Frame(popup, padding=14)
        frame.pack(fill="both", expand=True)
        content = tk.Text(frame, width=48, height=min(12, max(4, len(entries) * 3)),
                          wrap="word", borderwidth=0, font="TkDefaultFont")
        scrollbar = ttk.Scrollbar(frame, command=content.yview)
        content.configure(yscrollcommand=scrollbar.set)
        content.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        content.tag_configure("title", font=("Segoe UI", 11, "bold"))
        for title, description in entries:
            content.insert("end", title + "\n", "title")
            content.insert("end", description + "\n\n")
        content.configure(state="disabled")

        def close_popup():
            popup.after_cancel(timer)
            popup.destroy()
            on_close()

        ttk.Button(frame, text="Закрыть", command=close_popup).grid(
            row=1, column=0, columnspan=2, pady=(10, 0)
        )
        popup.protocol("WM_DELETE_WINDOW", close_popup)
        timer = popup.after(30000, close_popup)
        popup.update_idletasks()
        x = max(0, popup.winfo_screenwidth() - popup.winfo_reqwidth() - 36)
        y = max(0, popup.winfo_screenheight() - popup.winfo_reqheight() - 90)
        popup.geometry(f"+{x}+{y}")
        popup.lift()
        return close_popup

    def finish_pending(self):
        self.popup = None
        if self.pending:
            self.show_pending()

    def finish_test(self):
        self.test_popup = None
