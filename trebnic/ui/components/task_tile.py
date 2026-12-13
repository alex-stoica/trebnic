import flet as ft
from typing import Optional
from datetime import date

from config import NavItem, TaskFilter, COLORS, BORDER_RADIUS, FONT_SIZE_LG, SPACING_XS, SPACING_SM, SPACING_MD, PADDING_2XL
from events import event_bus, AppEvent
from i18n import t
from models.entities import Task, Project, AppState
from services.crypto import LOCKED_PLACEHOLDER
from ui.dialogs.base import create_option_item
from ui.presenters.task_presenter import TaskPresenter


class TaskTile:
    """Single task row component that emits events for user interactions.

    Instead of calling controller methods directly, this component emits events
    to the EventBus. The app layer subscribes to these events and dispatches
    to appropriate handlers. This decouples the UI from business logic.
    """

    def __init__(
        self,
        task: Task,
        is_done: bool,
        state: AppState,
        project: Optional[Project] = None,
    ) -> None:
        self.task = task
        self.is_done = is_done
        self.state = state
        self.display = TaskPresenter.create_display_data(task, project) 

    def _on_check(self, e: ft.ControlEvent) -> None:
        if self.is_done and not e.control.value:
            event_bus.emit(AppEvent.TASK_UNCOMPLETE_REQUESTED, self.task)
        elif not self.is_done and e.control.value:
            event_bus.emit(AppEvent.TASK_COMPLETE_REQUESTED, self.task)

    def _project_tag(self) -> ft.Container:
        name = self.display.project_name
        locked = name == LOCKED_PLACEHOLDER
        label = t("encrypted") if locked else name or t("choose_project")
        outline = ft.BorderSide(1, COLORS["border"])
        accent = ft.BorderSide(3, self.display.project_color) if name and not locked else outline
        return ft.Container(
            content=ft.Text(label, size=12, color=ft.Colors.ON_SURFACE, max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS),
            border=ft.Border(left=accent, top=outline, right=outline, bottom=outline),
            bgcolor=COLORS["input_bg"], padding=ft.Padding.symmetric(horizontal=6, vertical=2),
            margin=ft.Margin.only(right=4), max_width=132 if self.state.is_mobile else 240, tooltip=label,
            on_click=lambda _: event_bus.emit(AppEvent.TASK_ASSIGN_PROJECT_REQUESTED, self.task),
        )

    def _metadata_row(self) -> ft.Row:
        show_project = bool(self.display.project_name or self.state.projects)
        due = self.display.due_date_display
        today_in_today_view = (
            not self.is_done and self.state.selected_nav == NavItem.TODAY
            and self.state.task_filter == TaskFilter.TODAY and self.task.due_date == date.today()
        )
        tags = []
        if show_project or (due and not today_in_today_view):
            tags.append(ft.Container(
                min_width=58, padding=ft.Padding.symmetric(vertical=2),
                content=ft.Text(due or t("none_date"), size=11, color=COLORS["done_text"],
                                text_align=ft.TextAlign.END, no_wrap=True),
                on_click=None if self.is_done else lambda _: event_bus.emit(
                    AppEvent.TASK_DATE_PICKER_REQUESTED, self.task),
            ))
        if show_project:
            tags.append(self._project_tag())
        tags.append(self._time_summary())
        return ft.Row(tags, spacing=6, wrap=False, scroll=ft.ScrollMode.HIDDEN)

    def _menu(self) -> ft.PopupMenuButton:
        items = []
        if not self.is_done:
            items.append(create_option_item(ft.Icons.CANCEL_OUTLINED, t("score_mark_failed"),
                lambda e: event_bus.emit(AppEvent.TASK_FAIL_REQUESTED, self.task),
                color=COLORS["danger"], as_popup=True))
        items.append(create_option_item(ft.Icons.EDIT_OUTLINED, t("task_details"),
            lambda e: event_bus.emit(AppEvent.TASK_DETAILS_REQUESTED, self.task), as_popup=True))
        if self.task.due_date is not None or not self.task.reading_since:
            items.append(create_option_item(
                ft.Icons.NEXT_PLAN_OUTLINED,
                t("postpone_by_1_day"),
                lambda e: event_bus.emit(AppEvent.TASK_POSTPONE_REQUESTED, self.task),
                as_popup=True,
            ))
        items.extend([
            create_option_item(
                ft.Icons.CONTENT_COPY_OUTLINED,
                t("duplicate_task"),
                lambda e: event_bus.emit(AppEvent.TASK_DUPLICATE_REQUESTED, self.task),
                as_popup=True,
            ),
            ft.PopupMenuItem(),
            create_option_item(
                ft.Icons.INSIGHTS,
                t("stats"),
                lambda e: event_bus.emit(AppEvent.TASK_STATS_REQUESTED, self.task),
                as_popup=True,
            ),
            ft.PopupMenuItem(),
            create_option_item(
                ft.Icons.DELETE_OUTLINE,
                t("delete"),
                lambda e: event_bus.emit(AppEvent.TASK_DELETE_REQUESTED, self.task),
                color=COLORS["danger"],
                text_color=COLORS["danger"],
                as_popup=True,
            ),
        ])

        return ft.PopupMenuButton(
            width=36 if self.state.is_mobile else None,
            height=40 if self.state.is_mobile else None,
            padding=0 if self.state.is_mobile else None,
            icon=ft.Icons.MORE_HORIZ, 
            icon_color=COLORS["grey"], 
            tooltip=t("task_options"),
            menu_position=ft.PopupMenuPosition.UNDER, 
            items=items, 
        ) 

    def _build_title_row(self, title_color, title_style, size: int = None) -> ft.Control:
        """Build the title display, including lock icon if locked."""
        if self.display.is_locked:
            return ft.Row(
                [
                    ft.Icon(ft.Icons.LOCK, color=COLORS["done_text"], size=16),
                    ft.Text(
                        t("encrypted"),
                        weight="bold",
                        color=title_color or COLORS["done_text"],
                        style=title_style,
                        size=size or FONT_SIZE_LG,
                        italic=True,
                    ),
                ],
                spacing=SPACING_SM,
                tight=True,
            )
        return ft.Container(content=ft.Text(
            self.display.title, weight="bold", color=title_color, style=title_style, size=size or FONT_SIZE_LG,
            max_lines=2 if self.state.is_mobile else None,
            overflow=ft.TextOverflow.ELLIPSIS if self.state.is_mobile else None,
        ), expand=True if size else False, ink=True, border_radius=6,
            tooltip=t("task_details"),
            on_click=lambda e: event_bus.emit(AppEvent.TASK_DETAILS_REQUESTED, self.task))

    def _time_summary(self):
        estimate = t("details_estimated").format(time=self.display.estimated_display) if self.task.estimated_seconds else t("not_estimated")
        status = (t("score_failed") + " · ") if self.task.is_failed else ""
        return ft.Text(status + t("details_worked").format(time=self.display.spent_display) + " · " + estimate,
            size=11 if self.state.is_mobile else 13, color="#B8C0CC", no_wrap=True)

    def build(self) -> ft.Container:
        cb = ft.Checkbox(value=self.is_done, on_change=self._on_check)
        if self.task.is_failed:
            cb = ft.IconButton(ft.Icons.UNDO, tooltip=t("score_reopen"),
                on_click=lambda e: event_bus.emit(AppEvent.TASK_UNCOMPLETE_REQUESTED, self.task),
                icon_color=COLORS["danger"])
        title_style = (
            ft.TextStyle(decoration=ft.TextDecoration.LINE_THROUGH)
            if self.is_done else None
        )
        title_color = COLORS["done_text"] if self.is_done else None
        bg = COLORS["done_bg"] if self.is_done else COLORS["card"]

        mobile = self.state.is_mobile
        if mobile:
            cb.width, cb.height = 36, 40
        header = [cb, self._build_title_row(title_color, title_style, size=14 if mobile else FONT_SIZE_LG)]
        if self.is_done:
            missing_date = self.task.completed_at is None
            header.append(ft.IconButton(
                ft.Icons.EVENT_BUSY if missing_date else ft.Icons.INFO_OUTLINE,
                icon_color=COLORS["danger"] if missing_date else COLORS["grey"],
                tooltip=t("missing_completion_date") if missing_date else t("stats"),
                icon_size=18, width=36 if mobile else None, height=40 if mobile else None,
                on_click=lambda _: event_bus.emit(AppEvent.TASK_STATS_REQUESTED, self.task),
            ))
        else:
            if not mobile:
                header.insert(0, ft.Icon(ft.Icons.DRAG_INDICATOR, color=ft.Colors.GREY))
            header.extend([ft.IconButton(
                ft.Icons.PLAY_ARROW, icon_color=COLORS["accent"], tooltip=t("start_timer"),
                width=36 if mobile else None, height=40 if mobile else None,
                on_click=lambda _: event_bus.emit(AppEvent.TASK_START_TIMER_REQUESTED, self.task),
            ), self._menu()])

        lines = [ft.Row(header, spacing=2 if mobile else SPACING_MD), self._metadata_row()]
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=8, vertical=6) if mobile else PADDING_2XL,
            bgcolor=bg, border_radius=BORDER_RADIUS, data=self.task,
            content=ft.Column(lines, spacing=2 if mobile else SPACING_XS, tight=True),
        )
