"""Shared project names, icons, assignment fields and active filters."""
import flet as ft
from typing import Callable

from config import COLORS, FONT_SIZE_BASE, FONT_SIZE_LG
from i18n import t
from models.entities import Project
from services.crypto import LOCKED_PLACEHOLDER
from ui.helpers import form_dropdown


def project_label(project: Project) -> str:
    return t("encrypted") if project.name == LOCKED_PLACEHOLDER else project.name


def project_edge(color: str) -> ft.Border:
    return ft.Border.only(left=ft.BorderSide(3, color))


def project_icon(project: Project, size: int = FONT_SIZE_LG, *, accent: bool = True) -> ft.Control:
    if project.name == LOCKED_PLACEHOLDER:
        return ft.Icon(ft.Icons.LOCK_OUTLINE, size=size)
    icon = ft.Text(project.icon, size=size, max_lines=1)
    if not accent:
        return icon
    return ft.Container(content=icon, border=project_edge(project.color), padding=ft.Padding.only(left=5))


def project_dropdown(projects: list[Project], current_id: str | None) -> ft.Dropdown:
    by_id = {p.id: p for p in projects}

    def selected_icon(value):
        project = by_id.get(value)
        return project_icon(project) if project else None

    def change(e):
        field.leading_icon = selected_icon(field.value)
        field.update()

    field = form_dropdown(
        label=t("assign_to_project"), value=current_id or "",
        on_select=change,
        options=[ft.DropdownOption(key="", text=t("no_project"))] + [
            ft.DropdownOption(key=p.id, text=project_label(p), leading_icon=project_icon(p))
            for p in projects
        ],
    )
    field.leading_icon = selected_icon(current_id)
    return field


class SelectedProject(ft.Row):
    """The active project filter, in both navigation and task lists."""

    def __init__(self, project: Project, on_remove: Callable[[str], None], *, accent: bool = True) -> None:
        name = project_label(project)
        super().__init__([
            project_icon(project, accent=accent),
            ft.Text(name, size=FONT_SIZE_BASE, color=COLORS["grey"], weight="bold", max_lines=2,
                    overflow=ft.TextOverflow.ELLIPSIS, expand=True, expand_loose=True),
            ft.IconButton(ft.Icons.CLOSE, icon_size=18, icon_color=COLORS["grey"], width=44, height=44,
                          tooltip=t("remove_project_filter").format(project=name),
                          on_click=lambda _: on_remove(project.id)),
        ], spacing=4, tight=True)
