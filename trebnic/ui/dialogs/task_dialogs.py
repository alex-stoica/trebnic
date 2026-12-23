import flet as ft
from datetime import date, datetime, time, timedelta
from typing import Callable, Optional, List
from weakref import WeakKeyDictionary

from config import (
    COLORS,
    DIALOG_WIDTH_SM,
    DIALOG_WIDTH_MD,
    DATE_PICKER_YEARS,
    BORDER_RADIUS,
    SPACING_XS,
    SPACING_SM,
    SPACING_MD,
    SPACING_LG,
    SPACING_XL,
    SPACING_2XL,
    PADDING_MD,
    PADDING_LG,
    PADDING_XL,
    PADDING_2XL,
    PageType,
)
from database import DatabaseError
from models.entities import Task, AppState, TimeEntry
from services.logic import TaskService
from services.project_service import suggest_project
from services.time_entry_service import TimeEntryService
from ui.formatters import TimeFormatter
from ui.helpers import danger_btn, picker_date, SnackService
from ui.dialogs.base import open_dialog, create_option_item
from ui.components.project_controls import project_icon, project_label
from events import event_bus, AppEvent
from i18n import format_date, t


class DatePickerManager:
    """Manages DatePicker instances to prevent overlay memory leaks.

    Instead of creating new DatePickers for each dialog, this manager reuses
    a single picker per page and properly cleans up when pages are disposed.
    Uses WeakKeyDictionary with page objects as keys - this automatically
    removes entries when pages are garbage collected, avoiding the fragile
    id(page) approach where IDs can be reused after GC.
    """

    _instance: Optional["DatePickerManager"] = None
    _pickers: WeakKeyDictionary  # page -> picker (auto-cleanup on page GC)

    def __new__(cls) -> "DatePickerManager":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._pickers = WeakKeyDictionary()
        return cls._instance

    def get_picker(
        self,
        page: ft.Page,
        first_date: Optional[date] = None,
        last_date: Optional[date] = None,
    ) -> ft.DatePicker:
        """Get or create a DatePicker for the given page.

        Args:
            page: The Flet page
            first_date: Minimum selectable date (default: today)
            last_date: Maximum selectable date (default: 5 years from today)

        Returns:
            A DatePicker instance attached to the page's overlay
        """
        # Check if we have a valid picker for this page
        picker = self._pickers.get(page)
        if picker is not None:
            # Verify the picker is still in the overlay
            if picker in page.overlay:
                return picker
            # Picker was removed from overlay, create a new one

        # Create new picker
        picker = ft.DatePicker(
            first_date=first_date or date.today(),
            last_date=last_date or date.today() + timedelta(days=365 * 5),
        )
        page.overlay.append(picker)

        # Store reference (auto-cleanup when page is GC'd via WeakKeyDictionary)
        self._pickers[page] = picker

        return picker

    def remove_picker(self, page: ft.Page) -> None:
        """Explicitly remove the picker for a page."""
        picker = self._pickers.pop(page, None)
        if picker and picker in page.overlay:
            page.overlay.remove(picker)


# Module-level singleton
_picker_manager = DatePickerManager()


def get_date_picker(page: ft.Page) -> ft.DatePicker:
    """Get a reusable DatePicker for the given page.

    Public wrapper around _picker_manager to avoid importing the private singleton.
    """
    return _picker_manager.get_picker(
        page,
        first_date=date.today(),
        last_date=date.today() + timedelta(days=365 * DATE_PICKER_YEARS),
    )


class TaskDialogs:
    def __init__(
        self,
        page: ft.Page,
        state: AppState,
        task_service: TaskService,
        time_entry_service: TimeEntryService,
        snack: SnackService,
        navigate: Callable[[PageType], None] = None,
    ) -> None:
        self.page = page
        self.state = state
        self.task_service = task_service
        self.time_entry_service = time_entry_service
        self.snack = snack
        self.navigate = navigate

    def assign_project(self, task: Task) -> None:
        def select(pid: Optional[str]) -> None:
            async def _select() -> None:
                try:
                    await self.task_service.assign_project(task, pid)
                except DatabaseError:
                    self.snack.show(t("details_save_failed"))
                    return
                p = self.state.get_project_by_id(pid)
                name = project_label(p) if p else t("no_project")
                self.snack.show(t("task_assigned_to").replace("{name}", name))
                close()
                event_bus.emit(AppEvent.TASK_UPDATED, task)
                event_bus.emit(AppEvent.REFRESH_UI)
            self.page.run_task(_select)

        opts: List[ft.Control] = []
        suggested = suggest_project(task, self.state)
        for p in sorted(self.state.projects, key=lambda project: project != suggested):
            is_sel = task.project_id == p.id
            check_icon = (
                ft.Icon(ft.Icons.CHECK, color=COLORS["accent"], size=18)
                if is_sel else ft.Container(width=18)
            )
            row = ft.Row(
                [
                    project_icon(p, 18),
                    ft.Text(t("project_suggestion").format(name=project_label(p)) if p == suggested else project_label(p),
                            size=14, expand=True),
                    check_icon,
                ],
                spacing=SPACING_XL,
            )
            container = ft.Container(
                content=row,
                padding=ft.Padding.symmetric(vertical=PADDING_LG, horizontal=PADDING_2XL),
                border_radius=8,
                ink=True,
                on_click=lambda e, pid=p.id: select(pid),
            )
            opts.append(container)

        opts.append(ft.Divider(height=1, color=COLORS["border"]))

        unassign_row = ft.Row(
            [
                ft.Icon(ft.Icons.CLOSE, color=COLORS["done_text"], size=18),
                ft.Text(t("unassign"), size=14, color=COLORS["done_text"]),
            ],
            spacing=SPACING_XL,
        )
        unassign_container = ft.Container(
            content=unassign_row,
            padding=ft.Padding.symmetric(vertical=PADDING_LG, horizontal=PADDING_2XL),
            border_radius=8,
            ink=True,
            on_click=lambda e: select(None),
        )
        opts.append(unassign_container)

        content = ft.Container(
            width=DIALOG_WIDTH_SM,
            content=ft.Column(opts, tight=True, spacing=SPACING_SM),
        )

        _, close = open_dialog(
            self.page,
            t("assign_to_project"),
            content,
            lambda c: [ft.TextButton(t("cancel"), on_click=c)],
            scrollable=True,
        )

    def stats(self, task: Task) -> None:
        """Show task statistics dialog.

        Loads time entries asynchronously then displays the dialog.
        """
        async def load_and_show() -> None:
            time_entries = (
                await self.time_entry_service.load_time_entries_for_task(task.id)
                if task.id else []
            )
            if task.id and not self.state.history_loaded:
                await self.task_service.load_task(task.id)
            self._show_stats_dialog(task, time_entries)

        self.page.run_task(load_and_show)

    def _show_stats_dialog(self, task: Task, time_entries: List[TimeEntry]) -> None:
        """Internal: Build and show the stats dialog with loaded data."""
        project = self.state.get_project_by_id(task.project_id)
        pct = (
            (task.spent_seconds / task.estimated_seconds * 100)
            if task.estimated_seconds > 0 else 0
        )
        remaining = max(0, task.estimated_seconds - task.spent_seconds)

        def metric(icon, label, seconds, color):
            return ft.Column([
                ft.Row([ft.Icon(icon, size=14, color=color),
                        ft.Text(t(label), expand=True, size=12, weight="bold")],
                       spacing=SPACING_XS),
                ft.Text(TimeFormatter.seconds_to_display(seconds), size=12, color=COLORS["done_text"]),
            ], spacing=SPACING_XS, expand=True, tight=True)

        time_summary = ft.Container(
            content=ft.Row([
                metric(ft.Icons.TIMER, "time_spent", task.spent_seconds, COLORS["accent"]),
                metric(ft.Icons.HOURGLASS_EMPTY, "remaining", remaining, COLORS["orange"]),
                metric(ft.Icons.SCHEDULE, "estimated", task.estimated_seconds, COLORS["blue"]),
            ], spacing=SPACING_SM, vertical_alignment=ft.CrossAxisAlignment.START),
            bgcolor=COLORS["card"], padding=PADDING_MD, border_radius=BORDER_RADIUS,
        )

        progress_card = ft.Container(
            content=ft.Column(
                [
                    ft.Text(t("progress"), weight="bold"),
                    ft.ProgressBar(
                        value=min(pct / 100, 1.0),
                        color=COLORS["accent"],
                        bgcolor=COLORS["input_bg"],
                    ),
                    ft.Text(
                        t("pct_complete").replace("{pct}", f"{pct:.0f}"),
                        size=12,
                        color=COLORS["done_text"],
                    ),
                ],
                spacing=SPACING_MD,
            ),
            bgcolor=COLORS["card"],
            padding=PADDING_2XL,
            border_radius=BORDER_RADIUS,
        )

        project_row = ft.Container(
            content=ft.Row(
                [
                    project_icon(project, 16) if project else ft.Icon(ft.Icons.FOLDER, size=16, color=COLORS["done_text"]),
                    ft.Text(
                        t("project_colon").replace(
                            "{name}", project_label(project) if project else t("no_project")
                        ),
                        size=12,
                        color=COLORS["done_text"],
                    ),
                ],
                spacing=SPACING_MD,
            ),
            padding=ft.Padding.only(top=PADDING_LG),
        )

        entries_count = len(time_entries)
        entries_text = (
            t("one_time_entry") if entries_count == 1
            else t("n_time_entries").replace("{count}", str(entries_count))
        )

        def view_entries(e: ft.ControlEvent) -> None:
            close(e)
            self.state.viewing_task_id = task.id
            if self.navigate:
                self.navigate(PageType.TIME_ENTRIES)   

        entries_card = ft.Container(
            content=ft.Row(
                [
                    ft.Icon(ft.Icons.HISTORY, color=COLORS["accent"], size=18),
                    ft.Column(
                        [
                            ft.Text(t("time_entries_label"), weight="bold", size=13),
                            ft.Text(entries_text, color=COLORS["done_text"], size=12),
                        ],
                        spacing=SPACING_XS,
                        expand=True,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.ARROW_FORWARD,
                        icon_color=COLORS["accent"],
                        tooltip=t("view_all_time_entries"),
                        on_click=view_entries,
                    ),
                ],
                spacing=SPACING_LG,
            ),
            bgcolor=COLORS["card"],
            padding=PADDING_XL,
            border_radius=BORDER_RADIUS,
            on_click=view_entries,
            ink=True,
        )

        # Completion-date editor — only meaningful for done tasks. Persistent (not
        # just the one-shot completion modal) so legacy/edited completions can be set.
        is_done = any(td.id == task.id for td in self.state.done_tasks)
        dates = [ft.Row([
            ft.Icon(ft.Icons.EVENT_NOTE, size=16, color=COLORS["done_text"]),
            ft.Column([
                ft.Text(t("creation_date"), weight="bold", size=13),
                ft.Text(format_date(task.created_at, "%b %d, %Y %H:%M")
                        if task.created_at else t("date_not_recorded"), size=12, color=COLORS["done_text"]),
            ], spacing=SPACING_XS, expand=True),
        ], spacing=SPACING_MD)]
        if is_done:
            dates.append(self._build_completion_row(task))
        column_items = [
            time_summary,
            progress_card,
            entries_card,
            project_row,
            ft.Container(content=ft.Column(dates, tight=True, spacing=SPACING_SM),
                         bgcolor=COLORS["card"], padding=PADDING_MD, border_radius=BORDER_RADIUS),
        ]

        content = ft.Container(
            width=DIALOG_WIDTH_MD,
            content=ft.Column(
                column_items,
                spacing=SPACING_LG,
                tight=True,
            ),
        )

        _, close = open_dialog(
            self.page,
            t("stats_title").replace("{title}", task.title),
            content,
            lambda c: [ft.TextButton(t("close"), on_click=c)],
            scrollable=True,
            inset_padding=ft.Padding.symmetric(horizontal=16, vertical=20),
        )

    def confirm_delete(self, task: Task, on_confirm: Callable[[], None]) -> None:
        """Confirm before an irreversible task delete (no undo; cascades to entries)."""
        def do(e: ft.ControlEvent) -> None:
            close(e)
            on_confirm()

        content = ft.Container(
            width=DIALOG_WIDTH_MD,
            content=ft.Text(
                t("delete_task_confirm").replace("{title}", task.title),
                text_align=ft.TextAlign.CENTER,
            ),
        )
        _, close = open_dialog(
            self.page,
            t("delete_task_title"),
            content,
            lambda c: [ft.TextButton(t("cancel"), on_click=c), danger_btn(t("delete"), do)],
        )

    def log_time(self, on_pick: Callable[[Task], None]) -> None:
        """Pick a task to log past time against (pending + done, drafts excluded).

        Includes a search box so the list stays usable with many tasks; done tasks
        are visually distinct and sorted after pending ones.
        """
        pending = [tk for tk in self.state.tasks if not tk.is_draft]
        done = [tk for tk in self.state.done_tasks if not tk.is_draft]
        done_ids = {d.id for d in done}
        candidates = pending + done

        def choose(tk: Task) -> None:
            close()
            on_pick(tk)

        list_col = ft.Column(tight=True, spacing=SPACING_SM, scroll=ft.ScrollMode.AUTO, expand=True)

        def _row(tk: Task) -> ft.Container:
            project = self.state.get_project_by_id(tk.project_id)
            is_done = tk.id in done_ids
            row = ft.Row(
                [
                    project_icon(project, 16) if project else ft.Text("📋", size=16),
                    ft.Text(
                        tk.title,
                        size=14,
                        expand=True,
                        color=COLORS["done_text"] if is_done else None,
                        style=ft.TextStyle(decoration=ft.TextDecoration.LINE_THROUGH) if is_done else None,
                    ),
                    ft.Icon(ft.Icons.CHECK_CIRCLE, size=14, color=COLORS["done_text"]) if is_done else ft.Container(),
                ],
                spacing=SPACING_XL,
            )
            return ft.Container(
                content=row,
                padding=ft.Padding.symmetric(vertical=PADDING_LG, horizontal=PADDING_2XL),
                border_radius=8,
                ink=True,
                on_click=lambda e, picked=tk: choose(picked),
            )

        def _rebuild(query: str = "") -> None:
            q = query.strip().lower()
            matches = [tk for tk in candidates if q in tk.title.lower()] if q else candidates
            list_col.controls = (
                [_row(tk) for tk in matches]
                if matches else [ft.Text(t("no_tasks"), size=13, color=COLORS["done_text"])]
            )

        search = ft.TextField(
            hint_text=t("search"),
            prefix_icon=ft.Icons.SEARCH,
            border_color=COLORS["border"],
            bgcolor=COLORS["input_bg"],
            border_radius=8,
            dense=True,
            on_change=lambda e: (_rebuild(e.control.value), self.page.update()),
        )
        _rebuild()

        content = ft.Container(
            width=DIALOG_WIDTH_SM,
            height=400,
            content=ft.Column([search, list_col], tight=True, spacing=SPACING_MD, expand=True),
        )
        _, close = open_dialog(
            self.page,
            t("log_time_for"),
            content,
            lambda c: [ft.TextButton(t("cancel"), on_click=c)],
        )

    def _build_completion_row(self, task: Task) -> ft.Row:
        """Editable completion-date row for a done task (date + time)."""
        def _label() -> str:
            if task.completed_at:
                return format_date(task.completed_at, "%b %d, %Y %H:%M")
            return t("no_completion_date")

        value_text = ft.Text(_label(), size=12, color=COLORS["accent"])

        def _persist(new_dt: datetime) -> None:
            # A task cannot have been completed in the future; clamp to now.
            new_dt = min(new_dt, datetime.now())

            async def _save() -> None:
                await self.task_service.set_task_completed_at(task, new_dt)
                value_text.value = _label()
                self.snack.show(t("completion_date"))
                self.page.update()
                event_bus.emit(AppEvent.TASK_UPDATED, task)
                event_bus.emit(AppEvent.REFRESH_UI)
            self.page.run_task(_save)

        def edit(e: ft.ControlEvent) -> None:
            base = task.completed_at or datetime.now()
            # Dedicated past-capable pickers (not the shared due-date picker).
            date_picker = ft.DatePicker(
                first_date=date.today() - timedelta(days=365 * 10),
                last_date=date.today(),  # a task can't have been completed in the future
                value=base,
            )

            def on_date(ev: ft.ControlEvent) -> None:
                picked = ev.control.value
                if date_picker in self.page.overlay:
                    self.page.overlay.remove(date_picker)
                if picked is None:
                    return
                d = picker_date(picked)
                time_picker = ft.TimePicker(value=base.time())

                def on_time(tev: ft.ControlEvent) -> None:
                    tm = tev.control.value
                    if time_picker in self.page.overlay:
                        self.page.overlay.remove(time_picker)
                    chosen_time = tm if isinstance(tm, time) else base.time()
                    _persist(datetime(d.year, d.month, d.day, chosen_time.hour, chosen_time.minute))

                time_picker.on_change = on_time
                time_picker.on_dismiss = lambda x: (
                    self.page.overlay.remove(time_picker) if time_picker in self.page.overlay else None
                )
                self.page.overlay.append(time_picker)
                time_picker.open = True
                self.page.update()

            date_picker.on_change = on_date
            date_picker.on_dismiss = lambda x: (
                self.page.overlay.remove(date_picker) if date_picker in self.page.overlay else None
            )
            self.page.overlay.append(date_picker)
            date_picker.open = True
            self.page.update()

        return ft.Row([
            ft.Icon(ft.Icons.EVENT_AVAILABLE, size=16, color=COLORS["done_text"]),
            ft.Column([ft.Text(t("completion_date"), weight="bold", size=13), value_text],
                      spacing=SPACING_XS, expand=True),
            ft.IconButton(icon=ft.Icons.EDIT_CALENDAR, icon_color=COLORS["accent"],
                          tooltip=t("set_completion_date"), on_click=edit),
        ], spacing=SPACING_MD)

    def delete_recurrence(
        self,
        task: Task,
        on_delete_this: Callable[[Task], None],
        on_delete_all: Callable[[Task], None],
    ) -> None:
        """Show dialog for deleting a recurring task.

        Args:
            task: The recurring task to delete
            on_delete_this: Callback for deleting just this occurrence
            on_delete_all: Callback for deleting all recurring instances
        """
        def delete_this(e: ft.ControlEvent) -> None:
            close(e)
            on_delete_this(task)

        def delete_all(e: ft.ControlEvent) -> None:
            close(e)
            on_delete_all(task)

        content = ft.Container(
            width=DIALOG_WIDTH_MD,
            content=ft.Column(
                [
                    ft.Text(
                        t("task_is_recurring").replace("{title}", task.title),
                        size=14,
                    ),
                    ft.Divider(height=SPACING_2XL, color="transparent"),
                    create_option_item(
                        ft.Icons.DELETE_OUTLINE,
                        t("delete_this_occurrence"),
                        delete_this,
                        color=COLORS["orange"],
                    ),
                    ft.Text(
                        t("delete_occurrence_explanation"),
                        size=11,
                        color=COLORS["done_text"],
                    ),
                    ft.Divider(height=SPACING_LG, color="transparent"),
                    create_option_item(
                        ft.Icons.DELETE_FOREVER,
                        t("delete_all_occurrences"),
                        delete_all,
                        color=COLORS["danger"],
                    ),
                    ft.Text(
                        t("delete_all_explanation"),
                        size=11,
                        color=COLORS["done_text"],
                    ),
                ],
                spacing=SPACING_SM,
                tight=True,
            ),
        )

        _, close = open_dialog(
            self.page,
            t("delete_recurring_task"),
            content,
            lambda c: [ft.TextButton(t("cancel"), on_click=c)],
        )
