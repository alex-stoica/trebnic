import flet as ft
from dataclasses import replace
from datetime import datetime, date, time, timedelta
from typing import List, Tuple, Optional, Callable

from config import (
    COLORS,
    BORDER_RADIUS,
    PADDING_MD,
    PADDING_SM,
    PageType,
    GAP_THRESHOLD_SECONDS,
    FONT_SIZE_SM,
    FONT_SIZE_MD,
    FONT_SIZE_LG,
    FONT_SIZE_XL,
    FONT_SIZE_2XL,
    SPACING_XS,
    SPACING_SM,
    SPACING_MD,
    SPACING_LG,
    SPACING_XL,
    SPACING_2XL,
    PADDING_LG,
    PADDING_XL,
    DIALOG_WIDTH_MD,
    DURATION_KNOB_MIN_MINUTES,
)
from i18n import format_count, format_date, t
from database import DatabaseError
from models.entities import AppState, TimeEntry, Task
from services.logic import TaskService
from services.time_entry_service import TimeEntryService
from ui.formatters import TimeFormatter
from ui.components.project_controls import project_icon, project_label
from ui.helpers import SnackService, accent_btn, danger_btn, picker_date
from ui.dialogs.base import open_dialog
from events import event_bus, AppEvent


class TimeEntriesView:
    """Full-page view for displaying time entries for a specific task."""

    def __init__(
        self,
        page: ft.Page,
        state: AppState,
        task_service: TaskService,
        time_entry_service: TimeEntryService,
        snack: SnackService,
        navigate: Callable[[PageType], None],
    ) -> None:
        self.page = page
        self.state = state
        self.task_service = task_service
        self.time_entry_service = time_entry_service
        self.snack = snack
        self.navigate = navigate
        self._entries_container: Optional[ft.Column] = None
        self._total_text: Optional[ft.Text] = None
        self._header_text: Optional[ft.Text] = None
        self._stats_row: Optional[ft.Row] = None

    def _format_time(self, dt: datetime) -> str:
        """Format datetime to display time string."""
        return dt.strftime("%H:%M")

    def _format_time_with_seconds(self, dt: datetime) -> str: 
        """Format datetime with seconds for editing precision."""
        return dt.strftime("%H:%M:%S")

    def _format_date(self, dt: datetime) -> str:
        """Format datetime to display date string."""
        return format_date(dt, "%b %d, %Y")

    def _format_date_header(self, dt: datetime) -> str:
        """Format date for section header."""
        today = date.today()
        entry_date = dt.date()
        if entry_date == today:
            return t("today_label")
        yesterday = today - timedelta(days=1)
        if entry_date == yesterday:
            return t("yesterday_label")
        return format_date(dt, "%A, %b %d")

    def _get_task_for_entry(self, entry: TimeEntry) -> Optional[Task]:
        """Get the task associated with a time entry."""
        return self.state.get_task_by_id(entry.task_id)

    def _calculate_gaps(
        self, entries: List[TimeEntry]
    ) -> List[Tuple[str, int, datetime, datetime]]:
        gaps = []
        end = None
        for entry in sorted(entries, key=lambda e: e.start_time):
            if end is not None:
                seconds = int((entry.start_time - end).total_seconds())
                if seconds >= GAP_THRESHOLD_SECONDS:
                    gaps.append(("gap", seconds, end, entry.start_time))
            if entry.end_time and (end is None or entry.end_time > end):
                end = entry.end_time
        return gaps

    @staticmethod
    def _covered_seconds(entries):
        end = None
        total = 0
        for entry in sorted(entries, key=lambda e: e.start_time):
            if entry.end_time and (end is None or entry.end_time > end):
                start = max(entry.start_time, end) if end else entry.start_time
                total += max(0, int((entry.end_time - start).total_seconds()))
                end = entry.end_time
        return total

    def _build_timeline_dot(self, color: str, is_running: bool = False) -> ft.Container:
        """Build a timeline dot indicator."""
        size = 12 if not is_running else 14
        inner_content = None 
        if is_running:
            inner_content = ft.Container(
                width=6,
                height=6,
                border_radius=3,
                bgcolor=COLORS["white"],
            )
        return ft.Container(
            width=size,
            height=size,
            border_radius=size // 2,
            bgcolor=color,
            border=ft.Border.all(2, COLORS["bg"]) if is_running else None,
            content=inner_content,
            alignment=ft.Alignment(0, 0),
        )

    def _build_timeline_line(
        self, 
        height: int = 40, 
        color: str = COLORS["border"],
        dashed: bool = False,
    ) -> ft.Container:
        """Build a timeline connector line."""
        if dashed:
            return ft.Container(
                width=2,
                height=height,
                content=ft.Column(
                    [
                        ft.Container(
                            width=2,
                            height=4,
                            bgcolor=color,
                            border_radius=1,
                        )
                        for _ in range(height // 8)
                    ],
                    spacing=4,
                ),
            )
        return ft.Container(
            width=2,
            height=height,
            bgcolor=color,
            border_radius=1,
        )

    def _build_progress_bar(
        self, 
        duration_seconds: int, 
        max_seconds: int,
        color: str,
    ) -> ft.Container:
        """Build a horizontal progress bar for duration visualization."""
        progress = min(1.0, duration_seconds / max_seconds) if max_seconds > 0 else 0
        return ft.Container(
            content=ft.Stack( 
                [
                    ft.Container(
                        width=150,
                        height=8, 
                        bgcolor=COLORS["input_bg"],
                        border_radius=4,
                    ),
                    ft.Container(
                        width=max(4, progress * 150),
                        height=8,
                        bgcolor=color,
                        border_radius=4,
                    ),
                ],
            ),
            width=150,
            height=8,
        )

    def _open_log_date_picker(self, current: datetime, on_pick: Callable[[date], None]) -> None:
        """Open a DEDICATED past-capable date picker (never the shared due-date one).

        Created on demand and removed on dismiss so the reusable due-date picker's
        first_date=today contract is never mutated for logging.
        """
        picker = ft.DatePicker(
            first_date=date.today() - timedelta(days=365 * 10),
            last_date=date.today(),  # no future: you cannot have already done future work
            value=current,
        )

        def _handle(e: ft.ControlEvent) -> None:
            value = e.control.value
            if value is not None:
                on_pick(picker_date(value))
            if picker in self.page.overlay:
                self.page.overlay.remove(picker)

        picker.on_change = _handle
        picker.on_dismiss = lambda e: (
            self.page.overlay.remove(picker) if picker in self.page.overlay else None
        )
        self.page.overlay.append(picker)
        picker.open = True
        self.page.update()

    def _open_log_time_picker(self, current: datetime, on_pick: Callable[[time], None]) -> None:
        """Open a time picker, created on demand and removed on dismiss."""
        picker = ft.TimePicker(value=current.time())

        def _handle(e: ft.ControlEvent) -> None:
            value = e.control.value
            if isinstance(value, time):  # guard mobile TimePicker value typing
                on_pick(value)
            if picker in self.page.overlay:
                self.page.overlay.remove(picker)

        picker.on_change = _handle
        picker.on_dismiss = lambda e: (
            self.page.overlay.remove(picker) if picker in self.page.overlay else None
        )
        self.page.overlay.append(picker)
        picker.open = True
        self.page.update()

    def open_entry_editor(
        self, entry: Optional[TimeEntry] = None, task_id: Optional[int] = None
    ) -> None:
        """Add a new entry (entry=None) or edit an existing one.

        Uses explicit start + end (date + time) so there is no duration clamp:
        long sessions, cross-midnight spans and "9:15 -> 10:45" all work, and the
        start day can be moved into the past to log work done earlier. task_id lets
        the global "Log time" flow target a task without touching viewing_task_id.
        """
        is_edit = entry is not None
        if is_edit:
            task_id = entry.task_id
        elif task_id is None:
            task_id = self.state.viewing_task_id
        if task_id is None:
            return
        if is_edit and entry.is_running:
            self.snack.show(t("stop_timer_to_edit"), COLORS["danger"])
            return

        now = datetime.now().replace(second=0, microsecond=0)
        if is_edit:
            cur = {"start": entry.start_time, "end": entry.end_time or now}
        else:
            default_min = max(DURATION_KNOB_MIN_MINUTES, self.state.default_estimated_minutes or 30)
            cur = {"start": now - timedelta(minutes=default_min), "end": now}

        duration_text = ft.Text("", weight="bold", size=FONT_SIZE_LG)
        error_text = ft.Text("", color=COLORS["danger"], size=FONT_SIZE_SM, visible=False)
        save_btn = accent_btn(t("save"), lambda e: None)
        accepting_input = True

        async def cancel(e):
            nonlocal accepting_input
            if accepting_input:
                accepting_input = False
                close(e)

        cancel_btn = ft.TextButton(t("cancel"), on_click=cancel)

        def _refresh() -> None:
            delta = int((cur["end"] - cur["start"]).total_seconds())
            future = cur["end"] > datetime.now()
            valid = delta > 0 and not future
            duration_text.value = TimeFormatter.seconds_to_display(delta) if delta > 0 else "--"
            error_text.visible = not valid
            error_text.value = (
                t("no_future_time") if future else (t("end_after_start") if delta <= 0 else "")
            )
            save_btn.disabled = not accepting_input or not valid
            self.page.update()

        def _field_row(label_key: str, key: str) -> ft.Control:
            date_btn = ft.TextButton(
                self._format_date(cur[key]), icon=ft.Icons.CALENDAR_TODAY
            )
            time_btn = ft.TextButton(cur[key].strftime("%H:%M"), icon=ft.Icons.SCHEDULE)

            def pick_date(e: ft.ControlEvent) -> None:
                def applied(d: date) -> None:
                    cur[key] = cur[key].replace(year=d.year, month=d.month, day=d.day)
                    date_btn.content = self._format_date(cur[key])
                    _refresh()
                self._open_log_date_picker(cur[key], applied)

            def pick_time(e: ft.ControlEvent) -> None:
                def applied(tm: time) -> None:
                    cur[key] = cur[key].replace(hour=tm.hour, minute=tm.minute, second=0)
                    time_btn.content = cur[key].strftime("%H:%M")
                    _refresh()
                self._open_log_time_picker(cur[key], applied)

            date_btn.on_click = pick_date
            time_btn.on_click = pick_time
            return ft.Column(
                [
                    ft.Text(t(label_key), size=FONT_SIZE_LG, weight="bold"),
                    ft.Row([date_btn, time_btn], spacing=SPACING_SM),
                ],
                spacing=SPACING_XS,
            )

        warned = None

        async def save_async(e) -> None:
            nonlocal accepting_input, warned
            if not accepting_input or cur["end"] <= cur["start"] or cur["end"] > datetime.now():
                return
            accepting_input = False
            save_btn.disabled = cancel_btn.disabled = content.disabled = True
            self.page.update()
            try:
                interval = (cur["start"], cur["end"])
                if warned != interval and await self.time_entry_service.overlaps(*interval, entry.id if is_edit else None):
                    warned = interval
                    accepting_input = True
                    save_btn.disabled = cancel_btn.disabled = content.disabled = False
                    error_text.value = t("overlap_warning")
                    error_text.visible = True
                    self.page.update()
                    return
                if is_edit:
                    edited = replace(entry, start_time=cur["start"], end_time=cur["end"])
                    _, affected = await self.time_entry_service.save_entry_with_recompute(edited)
                    entry.start_time, entry.end_time = edited.start_time, edited.end_time
                else:
                    _, affected = await self.time_entry_service.add_manual_entry(
                        task_id, cur["start"], cur["end"]
                    )
            except (DatabaseError, ValueError):
                accepting_input = True
                save_btn.disabled = cancel_btn.disabled = content.disabled = False
                error_text.value = t("details_save_failed")
                error_text.visible = True
                self.page.update()
                return
            self.task_service.apply_spent(affected)
            close(None)
            self.snack.show(t("time_entry_updated") if is_edit else t("time_entry_added"))
            # Refresh task lists/stats regardless of which page is showing.
            event_bus.emit(AppEvent.REFRESH_UI)
            # Only rebuild this timeline when it's actually the task being viewed
            # (the global "Log time" flow targets a task that isn't on screen).
            if task_id == self.state.viewing_task_id:
                await self._refresh_async()

        save_btn.on_click = save_async

        content = ft.Container(
            width=DIALOG_WIDTH_MD,
            content=ft.Column(
                [
                    _field_row("start_label", "start"),
                    _field_row("end_label", "end"),
                    ft.Divider(height=SPACING_SM, color="transparent"),
                    ft.Row(
                        [
                            ft.Icon(ft.Icons.TIMER, size=18, color=COLORS["accent"]),
                            ft.Text(t("duration"), size=FONT_SIZE_LG, weight="bold"),
                            duration_text,
                        ],
                        spacing=SPACING_SM,
                    ),
                    error_text,
                ],
                tight=True,
                spacing=SPACING_MD,
            ),
        )

        _, close = open_dialog(
            self.page,
            t("edit_time_entry") if is_edit else t("add_time_entry"),
            content,
            lambda c: [cancel_btn, save_btn],
        )
        _refresh()

    def _build_entry_row(
        self, 
        entry: TimeEntry, 
        show_date: bool = False,
        max_duration: int = 3600,
        is_first: bool = False,
        is_last: bool = False,
    ) -> ft.Container:
        """Build a row for a single time entry with timeline."""
        task = self._get_task_for_entry(entry)
        project = self.state.get_project_by_id(task.project_id) if task else None

        project_color = project.color if project else COLORS["unassigned"]
        project_name = project_label(project) if project else t("no_project")

        start_str = self._format_time(entry.start_time)
        end_str = self._format_time(entry.end_time) if entry.end_time else t("now")
        duration_str = TimeFormatter.seconds_to_short(entry.duration_seconds)

        is_running = entry.end_time is None

        # Date header if needed
        date_header = None
        if show_date:
            date_header = ft.Container(
                content=ft.Row(
                    [
                        ft.Icon(
                            ft.Icons.CALENDAR_TODAY, 
                            size=14, 
                            color=COLORS["done_text"],
                        ),
                        ft.Text(
                            self._format_date_header(entry.start_time),
                            size=FONT_SIZE_LG,
                            color=COLORS["done_text"],
                            weight="bold",
                        ),
                    ],
                    spacing=SPACING_SM,
                ),
                padding=ft.Padding.only(left=30, bottom=SPACING_MD, top=SPACING_LG),
            )
 
        dot_color = COLORS["green"] if is_running else project_color
        timeline_col = ft.Column(
            [
                self._build_timeline_line(20)
                    if not is_first else ft.Container(height=20),
                self._build_timeline_dot(dot_color, is_running),
                self._build_timeline_line(20)
                    if not is_last else ft.Container(height=20),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=0,
        )
 
        time_col = ft.Container(
            content=ft.Column(
                [
                    ft.Text(start_str, size=FONT_SIZE_LG, weight="bold"),
                    ft.Text(end_str, size=FONT_SIZE_SM, color=COLORS["done_text"]),
                ],
                spacing=SPACING_XS,
                horizontal_alignment=ft.CrossAxisAlignment.END,
            ),
            width=55,
            on_click=lambda e, ent=entry: self.open_entry_editor(ent) if not ent.is_running else None,
            ink=not is_running,
            border_radius=4,
            padding=PADDING_SM,
            tooltip=t("click_to_edit") if not is_running else None,
        )
 
        project_bar = ft.Container(
            width=4,
            height=50,
            bgcolor=project_color,
            border_radius=2,
        )
 
        # On mobile, hide project badge since it's shown in the header
        project_badge = ft.Row(
            [
                ft.Container(
                    content=ft.Row(
                        [
                            project_icon(project, FONT_SIZE_SM) if project else ft.Text("📋", size=FONT_SIZE_SM),
                            ft.Text(
                                project_name,
                                size=FONT_SIZE_SM,
                                color=COLORS["white"],
                            ),
                        ],
                        spacing=SPACING_XS,
                        tight=True,
                    ),
                    bgcolor=COLORS["input_bg"],
                    padding=ft.Padding.symmetric(horizontal=PADDING_MD, vertical=2),
                    border_radius=10,
                ),
            ],
            spacing=SPACING_SM,
            visible=not self.state.is_mobile,
        )

        task_info = ft.Column(
            [
                project_badge,
                self._build_progress_bar(
                    entry.duration_seconds,
                    max_duration,
                    project_color,
                ),
            ],
            spacing=SPACING_SM,
            expand=True,
        )
 
        duration_badge = ft.Container(
            content=ft.Row(
                [
                    ft.Icon(
                        ft.Icons.TIMER if not is_running else ft.Icons.PLAY_ARROW,
                        size=14,
                        color=COLORS["white"] if is_running else COLORS["accent"],
                    ),
                    ft.Text(
                        duration_str,
                        size=FONT_SIZE_MD,
                        weight="bold",
                        color=COLORS["white"] if is_running else None,
                    ),
                ],
                spacing=SPACING_XS,
                tight=True,
            ),
            bgcolor=COLORS["green"] if is_running else COLORS["card"],
            padding=ft.Padding.symmetric(horizontal=PADDING_LG, vertical=PADDING_MD),
            border_radius=BORDER_RADIUS,
            border=None if is_running else ft.Border.all(1, COLORS["border"]),
            on_click=lambda e, ent=entry: self.open_entry_editor(ent) if not ent.is_running else None,
            ink=not is_running,
            tooltip=t("click_to_edit") if not is_running else None,
        )

        action_btns = ft.Row(
            [
                ft.IconButton(
                    icon=ft.Icons.DELETE_OUTLINE,
                    icon_color=COLORS["danger"],
                    icon_size=18,
                    tooltip=t("delete_entry"),
                    on_click=lambda e, eid=entry.id: self._delete_entry(eid),
                    visible=not is_running,
                ),
            ],
            spacing=0,
            tight=True,
        )

        row_content = ft.Container(
            content=ft.Row(
                [
                    timeline_col,
                    time_col, 
                    project_bar,
                    task_info,
                    duration_badge,
                    action_btns, 
                ],
                spacing=SPACING_XL,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            bgcolor=COLORS["card"],
            padding=ft.Padding.symmetric(horizontal=PADDING_LG, vertical=PADDING_MD),
            border_radius=BORDER_RADIUS,
            animate=ft.Animation(200, ft.AnimationCurve.EASE_OUT),
            border=ft.Border.all(1, COLORS["border"]),  
        )

        if date_header:
            return ft.Container(
                content=ft.Column([date_header, row_content], spacing=0),
            )
        return row_content

    def _build_gap_row(
        self, 
        gap_seconds: int, 
        start: datetime, 
        end: datetime,
    ) -> ft.Container:
        """Build a row showing a gap/pause between entries."""
        gap_str = TimeFormatter.seconds_to_short(gap_seconds)
        start_str = self._format_time(start)
        end_str = self._format_time(end)

        # Timeline with dashed line for gap
        timeline_col = ft.Column(
            [
                self._build_timeline_line(15, color=COLORS["gap_text"], dashed=True),
                ft.Container(
                    content=ft.Icon(
                        ft.Icons.PAUSE,
                        size=10,
                        color=COLORS["gap_text"],
                    ),
                    width=12,
                    height=12,
                    border_radius=6,
                    border=ft.Border.all(1, COLORS["gap_text"]),
                    alignment=ft.Alignment(0, 0),
                ),
                self._build_timeline_line(15, color=COLORS["gap_text"], dashed=True),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=0,
        )

        # Time range for gap
        time_col = ft.Container( 
            content=ft.Column(
                [
                    ft.Text(start_str, size=FONT_SIZE_SM, color=COLORS["gap_text"]),
                    ft.Text(end_str, size=FONT_SIZE_SM, color=COLORS["gap_text"]),
                ],
                spacing=0,
                horizontal_alignment=ft.CrossAxisAlignment.END,
            ),
            width=55, 
            padding=PADDING_SM,
        )

        # Gap info
        gap_info = ft.Row(
            [
                ft.Icon(
                    ft.Icons.COFFEE,
                    size=16,
                    color=COLORS["gap_text"],
                ),
                ft.Text(
                    f"{t('break_label')} · {gap_str}",
                    size=FONT_SIZE_MD,
                    color=COLORS["gap_text"],
                    italic=True,
                ),
            ],
            spacing=SPACING_MD,
        )

        return ft.Container(
            content=ft.Row(
                [
                    timeline_col,
                    time_col,
                    ft.Container(width=4),  # Spacer for alignment
                    gap_info,
                ],
                spacing=SPACING_XL,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            bgcolor=COLORS["gap_bg"],
            padding=ft.Padding.symmetric(horizontal=PADDING_LG, vertical=PADDING_SM),
            border_radius=BORDER_RADIUS,
            border=ft.Border.all(1, COLORS["gap_border"]),
            opacity=0.8,
        )

    def _build_stats_summary(
        self, 
        entries: List[TimeEntry], 
        gaps: List[Tuple[str, int, datetime, datetime]],
    ) -> ft.Container:
        """Build a summary stats row."""
        total_work = self._covered_seconds(entries)
        total_gaps = sum(g[1] for g in gaps)
        total_time = total_work + total_gaps
        efficiency = (total_work / total_time * 100) if total_time > 0 else 100
        entry_count = len(entries) 

        def stat_item(icon: str, label: str, value: str, color: str, sublabel: str = None) -> ft.Container:
            content_col = [
                ft.Row(
                    [
                        ft.Icon(icon, size=16, color=color), 
                        ft.Text(label, size=FONT_SIZE_LG, weight="bold", expand=True),
                    ],
                    spacing=SPACING_SM,
                ),
                ft.Text(value, size=FONT_SIZE_LG, color=color),
            ]
            if sublabel:
                content_col.append(ft.Text(sublabel, size=FONT_SIZE_SM, color=COLORS["done_text"]))
            
            return ft.Container(
                content=ft.Column(
                    content_col,
                    spacing=SPACING_XS,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                bgcolor=COLORS["card"],
                padding=PADDING_LG,
                border_radius=BORDER_RADIUS,
                expand=True,
                border=ft.Border.all(1, COLORS["border"]), 
            )

        return ft.Container(
            content=ft.Row(
                [
                    stat_item(
                        ft.Icons.TIMER,
                        t("work_time"),
                        TimeFormatter.seconds_to_short(total_work),
                        COLORS["accent"],
                        format_count(entry_count, "entry_singular", "entries_plural"),
                    ),
                    stat_item(
                        ft.Icons.COFFEE,
                        t("break_time"),
                        TimeFormatter.seconds_to_short(total_gaps),
                        COLORS["gap_text"],
                        format_count(len(gaps), "break_singular", "breaks_plural"),
                    ),
                    stat_item(
                        ft.Icons.SPEED,
                        t("efficiency"),
                        f"{efficiency:.0f}%",
                        COLORS["green"] if efficiency >= 80 else COLORS["orange"],
                    ),
                ],
                spacing=SPACING_MD,
            ),
            margin=ft.Margin.only(bottom=SPACING_XL),
        )

    def _delete_entry(self, entry_id: int) -> None:
        """Confirm, then delete a time entry and recompute the task's canonical spent."""
        def confirm(e: ft.ControlEvent) -> None:
            close(e)
            self.page.run_task(_delete_async)

        async def _delete_async() -> None:
            # Recompute in one transaction; persist_task no longer writes spent.
            affected = await self.time_entry_service.delete_entry_with_recompute(entry_id)
            self.task_service.apply_spent(affected)

            self.snack.show(t("time_entry_deleted"), COLORS["danger"])
            event_bus.emit(AppEvent.REFRESH_UI)
            await self._refresh_async()

        content = ft.Container(
            width=DIALOG_WIDTH_MD,
            content=ft.Text(t("delete_entry_confirm"), text_align=ft.TextAlign.CENTER),
        )
        _, close = open_dialog(
            self.page,
            t("delete_entry"),
            content,
            lambda c: [ft.TextButton(t("cancel"), on_click=c), danger_btn(t("delete"), confirm)],
        )

    def _go_back(self, e: ft.ControlEvent) -> None:
        """Navigate back to tasks."""
        self.state.viewing_task_id = None
        self.navigate(PageType.TASKS)

    async def _refresh_async(self) -> None:
        """Refresh the time entries display (async)."""
        if self._entries_container is None:
            return

        task_id = self.state.viewing_task_id
        task = self.state.get_task_by_id(task_id)

        if task_id:
            entries = await self.time_entry_service.load_time_entries_for_task(task_id)
        else:
            entries = []

        if task_id != self.state.viewing_task_id:
            return
        self._update_entries_display(entries, task)
        self.page.update()

    def _update_entries_display(self, entries: List[TimeEntry], task: Optional[Task]) -> None:
        """Update the entries container with the given entries."""
        if self._entries_container is None:
            return

        self._entries_container.controls.clear()

        if not entries:
            self._entries_container.controls.append(
                ft.Container(
                    content=ft.Column(
                        [
                            ft.Icon(
                                ft.Icons.TIMER_OFF_OUTLINED,
                                size=64,
                                color=COLORS["done_text"],
                            ),
                            ft.Text(
                                t("no_time_entries"),
                                size=FONT_SIZE_XL,
                                weight="bold",
                                color=COLORS["done_text"],
                            ),
                            ft.Text(
                                t("start_timer_hint"),
                                size=FONT_SIZE_MD,
                                color=COLORS["done_text"],
                            ),
                            ft.Button(
                                t("add_time_entry"),
                                icon=ft.Icons.ADD,
                                on_click=lambda e: self.open_entry_editor(),
                                bgcolor=COLORS["accent"],
                                color=COLORS["bg"],
                            ),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=SPACING_LG,
                    ),
                    alignment=ft.Alignment(0, 0),
                    padding=PADDING_XL * 3,
                )
            )
        else: 
            entries = sorted(entries, key=lambda e: e.start_time)
            gaps = self._calculate_gaps(entries) 
            self._entries_container.controls.append(
                self._build_stats_summary(entries, gaps)
            ) 
            max_duration = max(
                (e.duration_seconds for e in entries if e.end_time), 
                default=3600,
            )
            max_duration = max(max_duration, 1800)  # At least 30 min scale

            current_date = None
            gap_index = 0

            for i, entry in enumerate(entries):
                entry_date = entry.start_time.date()
                show_date = entry_date != current_date
                current_date = entry_date

                is_first = i == 0
                is_last = i == len(entries) - 1 and gap_index >= len(gaps)

                self._entries_container.controls.append(
                    self._build_entry_row(
                        entry, 
                        show_date=show_date,
                        max_duration=max_duration,
                        is_first=is_first,
                        is_last=is_last,
                    )
                )

                # Check for gap after this entry
                if gap_index < len(gaps):
                    gap_type, gap_seconds, gap_start, gap_end = gaps[gap_index]
                    if i + 1 < len(entries) and entries[i + 1].start_time == gap_end:
                        self._entries_container.controls.append(
                            self._build_gap_row(gap_seconds, gap_start, gap_end)
                        )
                        gap_index += 1

        total_seconds = sum(e.duration_seconds for e in entries if e.end_time)
        if self._total_text:
            self._total_text.value = f"{t('total_label')}: {TimeFormatter.seconds_to_short(total_seconds)}"

        if self._header_text:
            task_title = task.title if task else t("unknown_task")
            self._header_text.value = f"{t('time_entries_title')}: {task_title}"

    def refresh(self) -> None:
        """Refresh the time entries display (sync wrapper)."""
        self.page.run_task(self._refresh_async)

    def build(self) -> ft.Column:
        """Build the time entries view."""
        task_id = self.state.viewing_task_id
        task = self.state.get_task_by_id(task_id)

        back_btn = ft.IconButton(
            ft.Icons.ARROW_BACK,
            on_click=self._go_back,
            icon_color=COLORS["accent"],
        )

        self._header_text = ft.Text(
            f"{t('time_entries_title')}: {task.title if task else t('unknown_task')}",
            size=FONT_SIZE_2XL if not self.state.is_mobile else FONT_SIZE_XL,
            weight="bold",
            overflow=ft.TextOverflow.ELLIPSIS,
            expand=True,
        )

        self._total_text = ft.Text(
            f"{t('total_label')}: {TimeFormatter.seconds_to_short(0)}",
            size=FONT_SIZE_LG,
            color=COLORS["done_text"],
            weight="bold",
        )

        if self.state.is_mobile:
            header = ft.Column(
                [
                    ft.Row(
                        [
                            back_btn,
                            self._header_text,
                        ],
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Container(
                        content=self._total_text,
                        padding=ft.Padding.only(left=48),
                    ),
                ],
                spacing=0,
            )
        else:
            header = ft.Row(
                [
                    back_btn,
                    self._header_text,
                    ft.Container(expand=True),
                    self._total_text,
                ],
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )

        project = self.state.get_project_by_id(task.project_id) if task else None
        project_name = project_label(project) if project else t("no_project")
        subheader = ft.Container(
            content=ft.Row(
                [
                    project_icon(project, FONT_SIZE_LG) if project else ft.Text("📋", size=FONT_SIZE_LG),
                    ft.Text(project_name, size=FONT_SIZE_MD, color=COLORS["done_text"]),
                    ft.Container(expand=True),
                    ft.Text(
                        f"💡 {t('click_duration_hint')}",
                        size=FONT_SIZE_SM,
                        color=COLORS["done_text"],
                        italic=True,
                        visible=not self.state.is_mobile,
                    ),
                    ft.Button(
                        t("add_time_entry"),
                        icon=ft.Icons.ADD,
                        on_click=lambda e: self.open_entry_editor(),
                        bgcolor=COLORS["accent"],
                        color=COLORS["bg"],
                    ),
                ],
                spacing=SPACING_MD,
            ),
            padding=ft.Padding.symmetric(vertical=SPACING_SM),
        )

        self._entries_container = ft.Column(
            spacing=SPACING_XS,
            scroll=ft.ScrollMode.AUTO,
        )

        self.refresh()

        return ft.Column(
            [
                header,
                subheader,
                ft.Divider(height=SPACING_2XL, color="transparent"),
                self._entries_container,
            ],
            spacing=SPACING_LG,
            expand=True,
        )
