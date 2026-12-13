"""Selectable project rows in the navigation sidebar."""
import flet as ft
from typing import Callable

from config import BORDER_RADIUS_SM, COLORS, FONT_SIZE_BASE
from models.entities import Project
from services.crypto import LOCKED_PLACEHOLDER
from ui.components.project_controls import SelectedProject, project_icon, project_label


class ProjectSidebarItem(ft.ListTile):
    RAIL_WIDTH = 4

    def __init__(self, project: Project, on_toggle: Callable[[str], None],
                 on_edit: Callable[[Project], None]) -> None:
        self.project = project
        self._on_toggle = on_toggle
        super().__init__(
            dense=True,
            min_height=44, min_vertical_padding=2,
            min_leading_width=16, horizontal_spacing=8,
            content_padding=ft.Padding.only(left=7, right=8),
            visual_density=ft.VisualDensity.STANDARD,
            selected_color=COLORS["accent"],
            selected_tile_color=ft.Colors.TRANSPARENT,
            shape=ft.RoundedRectangleBorder(radius=BORDER_RADIUS_SM),
            data=project.id,
            on_click=self._on_click,
            on_long_press=lambda _: on_edit(self.project),
        )
        self.update_content(project)

    def _on_click(self, e: ft.ControlEvent) -> None:
        self._on_toggle(self.project.id)

    def update_content(self, project: Project) -> None:
        self.project = project
        name = project_label(project)
        self.tooltip = ft.Tooltip(message=name, trigger_mode=ft.TooltipTriggerMode.MANUAL)
        self.leading = None if self.selected else project_icon(project, accent=False)
        self.title = (SelectedProject(project, self._on_toggle, accent=False) if self.selected else
                      ft.Text(name, size=FONT_SIZE_BASE, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS))

    def with_color_rail(self) -> ft.Container:
        color = COLORS["border"] if self.project.name == LOCKED_PLACEHOLDER else self.project.color
        return ft.Container(content=self, border=ft.Border.only(left=ft.BorderSide(self.RAIL_WIDTH, color)))

    def set_selected(self, selected: bool) -> None:
        if self.selected != selected:
            self.selected = selected
            self.update_content(self.project)
