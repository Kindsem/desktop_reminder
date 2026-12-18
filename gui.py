import sqlite3
import tkinter as tk
from collections import Counter
from datetime import datetime, timedelta
from tkinter import font, messagebox, ttk

from database import CANCELLED, DONE, OVERDUE, REPEAT_OPTIONS, STATUSES, WAITING
from notifications import NotificationManager


ALL = "Все"
INPUT_FORMAT = "%Y-%m-%d %H:%M"
DISPLAY_FORMAT = "%d.%m.%Y %H:%M"
REPEAT_INTERVALS = {label: days for days, label in REPEAT_OPTIONS.items()}


class ReminderWindow:
    def __init__(self, root, database):
        self.root = root
        self.database = database
        self.title = tk.StringVar()
        self.description = tk.StringVar()
        self.due = tk.StringVar()
        self.repeat = tk.StringVar(value=REPEAT_OPTIONS[None])
        self.filter = tk.StringVar(value=ALL)
        self.counts = tk.StringVar()
        self.rows = {}
        self.notifications = NotificationManager(root, database, self.refresh)

        root.title("Напоминалка Windows 11")
        root.configure(background="#e5e5e5")
        root.protocol("WM_DELETE_WINDOW", self.close)
        ttk.Label(root, text="Напоминалка", background="#e5e5e5",
                  font=("Segoe UI", 17, "bold")).pack(pady=(12, 16))
        self.build_form()
        self.build_list()
        self.set_quick_time(5)
        self.refresh()
        root.update_idletasks()
        minimum_width = max(840, root.winfo_reqwidth())
        root.minsize(minimum_width, 440)
        root.geometry(f"{max(1000, minimum_width)}x640")
        self.notifications.start()

    def build_form(self):
        form = ttk.LabelFrame(self.root, text="Добавить новое напоминание", padding=10)
        form.pack(fill="x", padx=12)
        form.columnconfigure(1, weight=1)
        ttk.Label(form, text="Заголовок:").grid(row=0, column=0, sticky="w")
        title_entry = ttk.Entry(form, textvariable=self.title)
        title_entry.grid(row=0, column=1, sticky="ew", padx=(12, 0), pady=4)
        title_entry.focus_set()
        ttk.Label(form, text="Описание:").grid(row=1, column=0, sticky="w")
        ttk.Entry(form, textvariable=self.description).grid(
            row=1, column=1, sticky="ew", padx=(12, 0), pady=4
        )
        ttk.Label(form, text="Дата и время:").grid(row=2, column=0, rowspan=2, sticky="w")
        quick = ttk.Frame(form)
        quick.grid(row=2, column=1, sticky="w", padx=(12, 0), pady=(4, 0))
        quick_times = ((1, "1 мин"), (5, "5 мин"), (15, "15 мин"), (30, "30 мин"), (60, "1 час"))
        for minutes, label in quick_times:
            ttk.Button(quick, text=f"Через {label}",
                       command=lambda value=minutes: self.set_quick_time(value)).pack(
                side="left", padx=(0, 5)
            )
        ttk.Entry(form, textvariable=self.due).grid(
            row=3, column=1, sticky="ew", padx=(12, 0), pady=4
        )
        ttk.Label(form, text="Повтор:").grid(row=4, column=0, sticky="w")
        ttk.Combobox(form, values=tuple(REPEAT_INTERVALS), textvariable=self.repeat,
                     state="readonly", width=16).grid(
            row=4, column=1, sticky="w", padx=(12, 0), pady=4
        )
        actions = ttk.Frame(form)
        actions.grid(row=5, column=0, columnspan=2, pady=(8, 0))
        ttk.Button(actions, text="Добавить напоминание", command=self.add).pack(side="left")
        ttk.Button(actions, text="Тест уведомления", command=self.test_notification).pack(
            side="left", padx=(8, 0)
        )

    def build_list(self):
        toolbar = ttk.Frame(self.root, padding=(0, 2))
        toolbar.pack(fill="x", padx=14, pady=(12, 6))
        ttk.Label(toolbar, text="Фильтр по статусу:").pack(side="left")
        selector = ttk.Combobox(toolbar, values=(ALL, *STATUSES), textvariable=self.filter,
                                state="readonly", width=13)
        selector.pack(side="left", padx=8)
        selector.bind("<<ComboboxSelected>>", lambda event: self.refresh())
        ttk.Button(toolbar, text="Обновить", command=self.refresh).pack(side="left")
        ttk.Label(toolbar, textvariable=self.counts).pack(side="right", padx=(12, 0))

        panel = ttk.LabelFrame(self.root, text="Список напоминаний", padding=6)
        panel.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        table_font = font.nametofont("TkDefaultFont")
        date_width = table_font.measure(" 30.12.2026 23:59 ") + 12
        status_width = max(table_font.measure(status) for status in STATUSES) + 18
        columns = (
            ("id", "ID", 48), ("title", "Заголовок", 160),
            ("description", "Описание", 220), ("due", "Дата/Время", date_width),
            ("status", "Статус", status_width), ("created", "Создано", date_width),
        )
        ttk.Style(self.root).configure("Reminders.Treeview",
                                       rowheight=table_font.metrics("linespace") + 6)
        self.table = ttk.Treeview(panel, columns=[key for key, _, _ in columns],
                                  show="headings", selectmode="browse", style="Reminders.Treeview")
        for key, label, width in columns:
            self.table.heading(key, text=label)
            self.table.column(key, width=width, minwidth=width,
                              stretch=key in ("title", "description"))
        for status, color in ((WAITING, "#ffffff"), (DONE, "#bde8be"),
                              (OVERDUE, "#f2c1b6"), (CANCELLED, "#e4e4e4")):
            self.table.tag_configure(status, background=color)
        scrollbar = ttk.Scrollbar(panel, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.table.pack(fill="both", expand=True)
        self.table.bind("<Double-1>", self.show_details)
        self.table.bind("<Button-3>", self.show_menu)
        self.menu = tk.Menu(self.table, tearoff=False)
        self.menu.add_command(label=DONE, command=lambda: self.change_status(DONE))
        self.menu.add_command(label=CANCELLED, command=lambda: self.change_status(CANCELLED))
        self.menu.add_command(label="Остановить повтор", command=self.stop_repeat)
        self.menu.add_separator()
        self.menu.add_command(label="Удалить", command=self.delete)

    def set_quick_time(self, minutes):
        due = datetime.now().replace(second=0, microsecond=0) + timedelta(minutes=minutes)
        self.due.set(due.strftime(INPUT_FORMAT))

    def add(self):
        title = self.title.get().strip()
        if not title:
            messagebox.showwarning("Новое напоминание", "Введите заголовок.", parent=self.root)
            return
        try:
            due = datetime.strptime(self.due.get().strip(), INPUT_FORMAT)
        except ValueError:
            messagebox.showwarning("Дата и время", "Введите дату и время в формате ГГГГ-ММ-ДД ЧЧ:ММ.",
                                   parent=self.root)
            return
        if due <= datetime.now():
            messagebox.showwarning("Дата и время", "Укажите время в будущем.", parent=self.root)
            return
        try:
            reminder_id = self.database.add(
                title, self.description.get().strip(), due, REPEAT_INTERVALS[self.repeat.get()]
            )
        except sqlite3.Error as error:
            self.show_database_error(error)
            return
        self.title.set("")
        self.description.set("")
        self.repeat.set(REPEAT_OPTIONS[None])
        self.set_quick_time(5)
        self.refresh()
        self.show_confirmation("Успех", f"Напоминание добавлено! ID: {reminder_id}")

    def refresh(self):
        try:
            rows = self.database.snapshot()
        except sqlite3.Error as error:
            self.show_database_error(error)
            return
        counts = Counter(row["status"] for row in rows)
        summary = [f"Всего: {len(rows)}", *(f"{status}: {counts[status]}" for status in STATUSES)]
        self.counts.set(" | ".join(summary))
        selection = self.table.selection()
        self.table.delete(*self.table.get_children())
        self.rows.clear()
        selected_status = self.filter.get()
        for row in rows:
            if selected_status != ALL and row["status"] != selected_status:
                continue
            row_id = str(row["id"])
            self.rows[row_id] = row
            self.table.insert("", "end", iid=row_id, tags=(row["status"],), values=(
                row["id"], row["title"], row["description"],
                self.format_time(row["due_at"]), row["status"], self.format_time(row["created_at"]),
            ))
        if selection and selection[0] in self.rows:
            self.table.selection_set(selection[0])

    @staticmethod
    def format_time(timestamp):
        return datetime.fromtimestamp(timestamp).strftime(DISPLAY_FORMAT)

    def show_details(self, event):
        row = self.rows.get(self.table.identify_row(event.y))
        if row is None:
            return
        details = [
            row["description"],
            f"Дата и время: {self.format_time(row['due_at'])}",
            f"Статус: {row['status']}",
            f"Создано: {self.format_time(row['created_at'])}",
        ]
        if row["series_id"] is not None:
            repeat = REPEAT_OPTIONS[row["interval_days"]]
            if not row["series_active"]:
                repeat += " (остановлен)"
            details.append(f"Повтор: {repeat}")
        self.show_confirmation(row["title"], "\n".join(filter(None, details)), reminder=row)

    def cancel_from_details(self, reminder, dialog):
        try:
            if reminder["series_id"] is None:
                self.database.set_status(reminder["id"], CANCELLED)
            else:
                self.database.stop_series(reminder["series_id"])
        except sqlite3.Error as error:
            self.show_database_error(error, parent=dialog)
            return
        dialog.destroy()
        self.refresh()

    def show_menu(self, event):
        row_id = self.table.identify_row(event.y)
        if row_id:
            self.table.selection_set(row_id)
            self.menu.entryconfigure(
                "Остановить повтор", state="normal" if self.rows[row_id]["series_active"] else "disabled"
            )
            try:
                self.menu.tk_popup(event.x_root, event.y_root)
            finally:
                self.menu.grab_release()

    def change_status(self, status):
        selection = self.table.selection()
        if selection:
            try:
                self.database.set_status(int(selection[0]), status)
            except sqlite3.Error as error:
                self.show_database_error(error)
                return
            self.refresh()

    def stop_repeat(self):
        selection = self.table.selection()
        if not selection:
            return
        row = self.rows[selection[0]]
        if not row["series_active"]:
            return
        if messagebox.askyesno("Остановить повтор", f"Остановить повтор «{row['title']}»?", parent=self.root):
            try:
                self.database.stop_series(row["series_id"])
            except sqlite3.Error as error:
                self.show_database_error(error)
                return
            self.refresh()

    def delete(self):
        selection = self.table.selection()
        if not selection:
            return
        row = self.rows[selection[0]]
        if messagebox.askyesno("Удаление", f"Удалить напоминание «{row['title']}»?", parent=self.root):
            try:
                self.database.delete(row["id"])
            except sqlite3.Error as error:
                self.show_database_error(error)
                return
            self.refresh()

    def test_notification(self):
        self.notifications.show_test()
        self.show_confirmation("Тест", "Тестовое уведомление отправлено!")

    def show_confirmation(self, title, message, reminder=None):
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.transient(self.root)
        dialog.resizable(False, False)
        body = ttk.Frame(dialog, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="ⓘ", foreground="#0875c1", font=("Segoe UI", 22)).grid(
            row=0, column=0, padx=(0, 10)
        )
        ttk.Label(body, text=message, wraplength=420).grid(row=0, column=1, sticky="w")
        actions = ttk.Frame(body)
        actions.grid(row=1, column=1, sticky="e", pady=(14, 0))
        if reminder is not None:
            can_cancel = (reminder["series_active"] if reminder["series_id"] is not None
                          else reminder["status"] != CANCELLED)
            ttk.Button(
                actions, text="Отменить", state="normal" if can_cancel else "disabled",
                command=lambda: self.cancel_from_details(reminder, dialog),
            ).pack(side="left", padx=(0, 8))
        button = ttk.Button(actions, text="ОК", command=dialog.destroy)
        button.pack(side="left")
        dialog.bind("<Return>", lambda event: dialog.destroy())
        dialog.bind("<Escape>", lambda event: dialog.destroy())
        dialog.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dialog.winfo_reqwidth()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dialog.winfo_reqheight()) // 2
        dialog.geometry(f"+{max(0, x)}+{max(0, y)}")
        dialog.grab_set()
        button.focus_set()

    def show_database_error(self, error, parent=None):
        messagebox.showerror("Ошибка базы данных", f"Не удалось выполнить операцию.\n{error}",
                             parent=parent or self.root)

    def close(self):
        if messagebox.askyesno("Выход", "Вы уверены, что хотите выйти?", parent=self.root):
            self.notifications.stop()
            self.root.destroy()
