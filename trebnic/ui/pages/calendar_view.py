import logging

import flet as ft
from datetime import date, timedelta
from typing import Callable, List, Optional, Set, Tuple

from config import (
    COLORS, CALENDAR_HEADER_HEIGHT, DIALOG_WIDTH_XL, FONT_SIZE_MD,
    SPACING_XS, SPACING_SM, PADDING_SM, PADDING_LG,
)
from database import DatabaseError
from events import AppEvent, event_bus
from i18n import format_date, t

logger = logging.getLogger(__name__)
from models.entities import AppState, Task
from services.daily_notes_service import DailyNoteService
from ui.helpers import SnackService, markdown_text
from ui.dialogs.base import open_dialog
from ui.components.project_controls import project_edge


class CalendarView:
    def __init__(
        self,
        page: ft.Page,
        state: AppState,
        daily_notes_service: DailyNoteService,
        snack: SnackService,
        on_update: Optional[Callable[[], None]] = None,
        on_open_notes: Optional[Callable[[date], None]] = None,
    ) -> None:
        self.page = page
        self.state = state
        self._daily_notes_svc = daily_notes_service
        self._snack = snack
        self.on_update = on_update
        self._on_open_notes = on_open_notes
        self._note_dates: Set[date] = set()

    def get_visible_range(self) -> Tuple[date, date]:
        """Return (start, end) dates for the currently visible calendar window."""
        today = date.today()
        if self.state.is_mobile:
            start = today - timedelta(days=1) + timedelta(days=self.state.calendar_offset * 4)
            end = start + timedelta(days=3)
        else:
            week_start = today - timedelta(days=today.weekday())
            start = week_start + timedelta(weeks=self.state.calendar_offset)
            end = start + timedelta(days=6)
        return start, end

    def _open_daily_note(self, note_date: date) -> None:
        """Preview a daily note and open its editor."""
        md = markdown_text(f"*{t('no_note_yet')}*")

        content = ft.Container(
            width=DIALOG_WIDTH_XL,
            content=ft.Column(
                [md],
                tight=True,
                spacing=8,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
        )

        date_str = format_date(note_date, "%b %d, %Y")

        def go_to_notes(e: ft.ControlEvent) -> None:
            close(e)
            if self._on_open_notes:
                self._on_open_notes(note_date)

        def make_actions(close_fn: Callable) -> list:
            actions = [ft.TextButton(t("close"), on_click=close_fn)]
            if self._on_open_notes and (note_date == date.today() or note_date in self._note_dates):
                actions.append(ft.TextButton(t("edit_in_notes"), icon=ft.Icons.EDIT, on_click=go_to_notes))
            return actions

        _, close = open_dialog(
            self.page,
            f"{t('daily_note')} - {date_str}",
            content,
            make_actions,
        )

        # Load existing note content
        async def _load() -> None:
            try:
                note = await self._daily_notes_svc.get_note(note_date)
            except DatabaseError:
                self._snack.show(t("notes_load_failed"), COLORS["danger"])
                return
            if note and note.content.strip():
                md.value = note.content
            self.page.update()

        self.page.run_task(_load)

    def _get_tasks_for_date(self, d: date) -> Tuple[List[Task], List[Task]]:
        pending = [task for task in self.state.tasks if task.due_date == d]
        done = [task for task in self.state.done_tasks
                if (task.completed_at.date() if task.completed_at else task.due_date) == d]
        return pending, done

    def _create_chip(self, task: Task, is_done: bool = False) -> ft.Container:
        project = self.state.get_project_by_id(task.project_id)
        color = project.color if project else COLORS["unassigned"]

        if is_done:
            return ft.Container(
                content=ft.Text(
                    f"{t('score_failed')} · {task.title}" if task.is_failed else task.title,
                    size=FONT_SIZE_MD,
                    max_lines=3,
                    overflow=ft.TextOverflow.ELLIPSIS,
                    style=ft.TextStyle(decoration=ft.TextDecoration.LINE_THROUGH),
                    color=COLORS["danger"] if task.is_failed else COLORS["done_text"],
                ),
                bgcolor=COLORS["done_bg"],
                border=project_edge(color) if project else None,
                padding=ft.Padding.symmetric(horizontal=4, vertical=2),
                border_radius=4,
                margin=ft.Margin.only(bottom=2),
                on_click=lambda e: event_bus.emit(AppEvent.TASK_DETAILS_REQUESTED, task),
            )

        return ft.Container(
            content=ft.Text(
                task.title,
                size=FONT_SIZE_MD,
                max_lines=3,
                overflow=ft.TextOverflow.ELLIPSIS,
            ),
            bgcolor=COLORS["input_bg"],
            border=project_edge(color) if project else None,
            padding=ft.Padding.symmetric(horizontal=4, vertical=2),
            border_radius=4,
            margin=ft.Margin.only(bottom=2),
            on_click=lambda e: event_bus.emit(AppEvent.TASK_DETAILS_REQUESTED, task),
        )

    def _create_day_column(
        self, d: date, today: date, is_mobile: bool = False, window: Optional[dict] = None,
    ) -> ft.Container:
        pending, done = self._get_tasks_for_date(d) if window is None else window.get(d, ([], []))
        has_note = d in self._note_dates

        is_today = d == today
        is_past = d < today
        is_weekend = d.weekday() >= 5

        items = [self._create_chip(t) for t in pending]
        items.extend(self._create_chip(t, is_done=True) for t in done)

        # Weekend headers get a faint warm tint when not today/past
        if is_today:
            header_bg = COLORS["accent"]
        elif is_past:
            header_bg = COLORS["done_bg"]
        elif is_weekend:
            header_bg = COLORS["calendar_header"]
        else:
            header_bg = COLORS["card"]
        header_color = COLORS["on_accent"] if is_today else COLORS["done_text"]

        day_num_size = 16 if is_mobile else 14
        note_icon_size = 12 if is_mobile else 10

        date_line = [ft.Text(str(d.day), size=day_num_size, weight="bold", color=header_color)]
        if has_note:
            date_line.append(
                ft.Icon(ft.Icons.STICKY_NOTE_2_OUTLINED, size=note_icon_size, color=header_color),
            )

        header = ft.Container(
            content=ft.Column(
                [
                    ft.Text(format_date(d, "%a"), size=FONT_SIZE_MD, color=header_color),
                    ft.Row(date_line, alignment=ft.MainAxisAlignment.CENTER, spacing=2),
                ],
                tight=True,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=0,
            ),
            bgcolor=header_bg,
            padding=ft.Padding.symmetric(horizontal=4, vertical=3),
            border_radius=6,
            min_height=CALENDAR_HEADER_HEIGHT,
            alignment=ft.Alignment(0, 0),
            on_click=lambda e, day=d: self._open_daily_note(day),
            ink=True,
        )

        content_control = (
            ft.ListView(items, expand=True, spacing=SPACING_XS)
            if items
            else ft.Text(
                "\u2014",
                size=10,
                color=COLORS["done_text"],
                text_align=ft.TextAlign.CENTER,
            )
        )

        content = ft.Container(
            content=content_control,
            padding=PADDING_SM,
            expand=True,
            alignment=ft.Alignment(0, -1),
        )

        # Weekend columns get a slightly lighter border
        if is_today:
            border_color = COLORS["accent"]
        elif is_weekend:
            border_color = COLORS["calendar_border"]
        else:
            border_color = COLORS["border"]

        return ft.Container(
            content=ft.Column(
                [header, content],
                spacing=SPACING_SM,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
            expand=True,
            border=ft.Border.all(1, border_color),
            border_radius=6,
        )

    def _navigate(self, delta: int) -> None:
        """Navigate forward or backward by one window (7 days on desktop, 4 on mobile)."""
        self.state.calendar_offset += delta
        if self.on_update:
            ft.context.disable_auto_update()
            self.on_update()

    async def _load_note_dates(self, start: date, end: date) -> None:
        """Load which dates have daily notes for the visible range."""
        request = self._notes_request = object()
        try:
            dates = await self._daily_notes_svc.get_dates_with_notes(start, end)
        except DatabaseError:
            logger.exception("Failed to load note dates for %s - %s", start, end)
            dates = set()
            if self._notes_request is request:
                self._snack.show(t("notes_load_failed"), COLORS["danger"])
        if self._notes_request is request:
            self._note_dates = dates

    def build(self, window: Optional[dict] = None) -> ft.Column:
        today = date.today()
        is_mobile = self.state.is_mobile
        start, end = self.get_visible_range()
        num_days = 4 if is_mobile else 7
        days = [start + timedelta(days=i) for i in range(num_days)]

        date_range = f"{format_date(days[0], '%b %d')} – {format_date(days[-1], '%b %d, %Y')}"

        nav_controls = ft.Row(
            [
                ft.IconButton(
                    icon=ft.Icons.CHEVRON_LEFT,
                    icon_color=COLORS["accent"],
                    tooltip=t("previous_four_days" if is_mobile else "previous_week"),
                    on_click=lambda e: self._navigate(-1),
                ),
                ft.IconButton(
                    icon=ft.Icons.CHEVRON_RIGHT,
                    icon_color=COLORS["accent"],
                    tooltip=t("next_four_days" if is_mobile else "next_week"),
                    on_click=lambda e: self._navigate(1),
                ),
            ],
            spacing=0,
            tight=True,
        )

        header_row = ft.Row(
            [
                ft.Icon(ft.Icons.CALENDAR_VIEW_WEEK, color=COLORS["accent"], size=20),
                ft.Row([
                    ft.Text(t("calendar"), size=18, weight="bold"),
                    ft.Text(date_range, color=COLORS["done_text"], size=FONT_SIZE_MD),
                ], expand=True, wrap=True, spacing=SPACING_SM, run_spacing=0),
                nav_controls,
            ],
            spacing=SPACING_SM,
        )

        day_columns = [self._create_day_column(d, today, is_mobile, window) for d in days]

        calendar_row = ft.Row(
            day_columns,
            spacing=SPACING_SM,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
            expand=True,
        )

        calendar_container = ft.Container(
            content=calendar_row,
            expand=True,
            padding=ft.Padding.only(top=PADDING_LG),
        )

        return ft.Column([header_row, calendar_container], expand=True)
