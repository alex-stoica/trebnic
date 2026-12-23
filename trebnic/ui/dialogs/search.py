import flet as ft

from config import COLORS
from database import db, DatabaseError
from i18n import format_date, t
from models.entities import DailyNote, Task
from services import chat_session
from ui.dialogs.base import open_dialog
from ui.dialogs.task_details import TaskDetailsPanel


async def open_search(app):
    epoch, generation = chat_session.epoch(), db.data_generation

    def current():
        return (generation == db.data_generation and epoch == chat_session.epoch()
                and not app.auth_ctrl.needs_unlock)

    if not current() or not await app.note_editor_view.flush_draft():
        return
    try:
        tasks = [Task.from_dict(row) for row in await db.load_tasks() if not row.get("is_draft")]
        notes = [DailyNote.from_dict(row) for row in await db.get_all_daily_notes(limit=None)]
    except DatabaseError:
        app.snack.show(t("failed"), COLORS["danger"])
        return
    if not current():
        return

    def select(item):
        if not current():
            return
        close()
        if isinstance(item, Task):
            TaskDetailsPanel(app.page, app.state, app.service, item, app.snack).open()
        else:
            app.notes_view.open_editor(item.date)

    results = ft.ListView(expand=True, spacing=4)
    entries = [(task, task.title, task.notes or "") for task in tasks]
    entries.extend((note, format_date(note.date, "%b %d, %Y"), note.content) for note in notes)

    async def search(e):
        if not current():
            return
        query = (e.control.value or "").strip().casefold()
        results.controls.clear()
        if query:
            for item, title, body in entries:
                index = body.casefold().find(query)
                if query not in title.casefold() and index < 0:
                    continue
                icon = ft.Icons.NOTE if isinstance(item, DailyNote) else (
                    ft.Icons.CHECK_CIRCLE if item.completed_at else ft.Icons.RADIO_BUTTON_UNCHECKED)
                preview = body[max(0, index - 25):max(0, index) + 70].strip()
                results.controls.append(ft.ListTile(
                    leading=ft.Icon(icon), title=ft.Text(title, max_lines=2),
                    subtitle=ft.Text(preview, max_lines=2) if preview else None,
                    on_click=lambda e, value=item: select(value),
                ))
            if not results.controls:
                results.controls.append(ft.Text(t("no_data_yet")))
        app.page.update()

    field = ft.TextField(autofocus=True, on_change=search, prefix_icon=ft.Icons.SEARCH)
    _, close = open_dialog(app.page, t("search"), ft.Column([field, results], width=480, height=400),
                           lambda cancel: [ft.TextButton(t("cancel"), on_click=cancel)])
