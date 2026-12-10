"""Project navigation rows."""
import flet as ft
from typing import Callable

from config import COLORS, FONT_SIZE_LG, FONT_SIZE_XL, SPACING_LG, SIDEBAR_ITEM_PADDING_LEFT, PADDING_LG
from models.entities import Project
from services.crypto import LOCKED_PLACEHOLDER
from ui.components.project_controls import project_icon, project_label


class ProjectSidebarItem(ft.Container):
    def __init__(self, project: Project, on_toggle: Callable[[str], None]) -> None:
        self.project = project
        self._on_toggle = on_toggle
        super().__init__(
            content=ft.Row(
                [
                    project_icon(project, FONT_SIZE_XL, accent=False),
                    ft.Text(project_label(project), size=FONT_SIZE_LG, expand=True),
                ],
                spacing=SPACING_LG,
            ),
            margin=ft.Margin.only(left=SIDEBAR_ITEM_PADDING_LEFT - 18),
            border=ft.Border.only(left=ft.BorderSide(4, COLORS['border'] if project.name == LOCKED_PLACEHOLDER else project.color)),
            padding=ft.Padding.only(left=8, top=PADDING_LG, bottom=PADDING_LG, right=PADDING_LG),
            border_radius=0,
            data=project.id,
            on_click=self._on_click,
        )

    def _on_click(self, e: ft.ControlEvent) -> None:
        self._on_toggle(self.project.id)

    def update_content(self, project: Project) -> None:
        self.project = project
        self.border = ft.Border.only(left=ft.BorderSide(4, COLORS['border'] if project.name == LOCKED_PLACEHOLDER else project.color))
        self.content = ft.Row(
            [
                project_icon(project, FONT_SIZE_XL, accent=False),
                ft.Text(project_label(project), size=FONT_SIZE_LG, expand=True),
            ],
            spacing=SPACING_LG,
        )

    def set_selected(self, selected: bool) -> None:
        self.bgcolor = COLORS["accent"] if selected else None
