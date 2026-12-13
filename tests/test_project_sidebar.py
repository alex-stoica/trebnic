from unittest.mock import Mock

import flet as ft
import pytest

import i18n
from app import TrebnicApp
from config import NavItem
from models.entities import AppState, Project
from services.crypto import LOCKED_PLACEHOLDER
from ui.components.project_controls import SelectedProject
from ui.navigation import NavigationManager
from ui.pages.task_view import TasksView


@pytest.mark.parametrize("mobile", [True, False])
def test_project_group_disclosure_selection_and_rebuild(mobile):
    app = TrebnicApp.__new__(TrebnicApp)
    app.page = Mock()
    app.state = AppState(projects=[Project(str(n), f"Sample {n}", "●", "blue") for n in range(7)])
    app.project_dialogs, app.project_btns, app.event_bus = Mock(), {}, Mock()
    app.settings_menu = None
    app.nav_manager = NavigationManager(app.page, app.state)
    app._build_projects_section()
    drawer, sidebar = ft.NavigationDrawer(), ft.Container()
    nav_content = ft.Column([app.nav_projects, app.projects_items])
    app.nav_manager.wire(
        {NavItem.PROJECTS: app.nav_projects}, app.project_btns, app.projects_items,
        drawer, sidebar, ft.IconButton(), nav_content, None, None, None, None,
    )
    app.nav_manager.handle_resize(mobile)
    assert (drawer.controls[0].content if mobile else sidebar.content) is nav_content

    header = app.nav_projects
    header.on_click(None)
    assert not app.projects_items.visible and not header.leading.expanded
    assert header.leading.content.icon == ft.Icons.CHEVRON_RIGHT
    header.trailing.on_click(None)
    app.project_dialogs.open.assert_called_once()
    assert not app.projects_items.visible
    header.on_click(None)
    first = app.project_btns["0"]
    first.on_long_press(None)
    app.project_dialogs.open.assert_called_with(first.project)
    assert not app.state.selected_projects
    first.on_click(None)
    assert app.state.selected_projects == {"0"} and first.selected
    if mobile:
        app.page.run_task.assert_called_once_with(app.page.close_drawer)
    header.on_click(None)
    app.state.projects[0].name = "A renamed project with a long title"
    app.rebuild_sidebar()
    assert app.project_btns["0"] is first and first.selected and header.selected
    assert isinstance(first.title, SelectedProject)
    assert first.title.controls[1].value == first.tooltip.message == app.state.projects[0].name
    assert first.tooltip.trigger_mode == ft.TooltipTriggerMode.MANUAL
    assert not app.projects_items.visible and not header.leading.expanded
    header.on_click(None)
    assert app.projects_items.visible and header.leading.expanded
    assert header.leading.content.icon == ft.Icons.EXPAND_MORE
    assert app._project_rows.scroll == ft.ScrollMode.AUTO
    assert [segment.content for segment in app._project_rows.controls] == list(app.project_btns.values())
    first.title.controls[-1].on_click(None)
    assert not app.state.selected_projects and not first.selected

    guide = app.projects_items.controls[0]
    arrow_center = header.content_padding.left + header.leading.content.size / 2
    rail = app._project_rows.controls[0].border.left
    assert arrow_center == guide.margin.left + rail.width / 2
    parent_start = header.content_padding.left + header.min_leading_width + header.horizontal_spacing
    child_start = guide.margin.left + rail.width + first.content_padding.left + first.min_leading_width + first.horizontal_spacing
    assert 8 <= child_start - parent_start <= 10
    assert first.title.max_lines == 2 and first.min_height >= 44


@pytest.mark.parametrize("language", ["en", "ro"])
def test_locked_project_labels_and_tooltips_follow_language(monkeypatch, language):
    from ui.components.project_sidebar_item import ProjectSidebarItem

    monkeypatch.setattr(i18n, "_current_language", language)
    project = Project("sample", LOCKED_PLACEHOLDER, "●", "blue")
    row = ProjectSidebarItem(project, Mock(), Mock())
    assert row.title.value == row.tooltip.message == i18n.t("encrypted")
    assert isinstance(row.leading, ft.Icon)
    state = AppState(projects=[project], selected_projects={project.id})
    view = TasksView(Mock(), state, Mock(), Mock())
    view.build()
    selected, = view._project_filters.controls
    row.set_selected(True)
    for control in (row.title, selected):
        assert isinstance(control, SelectedProject)
        icon, name, close = control.controls
        assert icon.icon == ft.Icons.LOCK_OUTLINE and name.value == i18n.t("encrypted")
        assert close.tooltip == i18n.t("remove_project_filter").format(project=name.value)
    assert view._quick_project_label() == i18n.t("encrypted")
