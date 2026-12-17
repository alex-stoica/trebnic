from datetime import date, timedelta
from unittest.mock import Mock, AsyncMock

import flet as ft
import pytest

from config import NavItem, PageType, TaskFilter
from ui.components.project_controls import SelectedProject
from events import event_bus
from formatters import TimeFormatter
from models.entities import AppState, Task, Project
from ui.pages.task_view import TasksView
from ui.components.task_tile import TaskTile
from ui.components.timer_widget import TimerWidget
from ui.navigation import NavigationManager


@pytest.fixture
def view():
    event_bus.clear()
    state = AppState()
    state.is_mobile = True
    state.selected_nav = NavItem.TODAY
    state.task_filter = TaskFilter.TODAY
    state.projects = [Project("work", "Work", "folder", "blue")]
    svc = Mock()
    svc.get_filtered_tasks = AsyncMock(return_value=([], []))
    svc.add_task = AsyncMock(return_value=Task("Example",0,900,None,None,id=1))
    page, snack = Mock(), Mock()
    result = TasksView(page, state, svc, snack)
    result.build()
    yield result
    event_bus.clear()


async def test_no_date_and_no_project_override_view_defaults(view):
    view.state.selected_projects = {"work"}
    assert view._resolved_due_date() is None
    assert view._resolved_project() == "work"
    view._set_quick_due(None)
    view._set_quick_project(None)
    view.task_input.value = "Example"
    await view._on_submit(None)
    kwargs = view.service.add_task.await_args.kwargs
    assert kwargs["due_date"] is None
    assert kwargs["project_id"] is None
    view.snack.show.assert_called_once()


def test_upcoming_capture_does_not_invent_a_due_date(view):
    view._on_filter_change("next")
    assert view._resolved_due_date() is None
    assert view._quick_due_text.value == view._quick_due_label()
    assert view.pending_details["estimated_minutes"] == 0


@pytest.mark.parametrize("nav", [NavItem.INBOX, NavItem.TODAY, NavItem.PROJECTS])
@pytest.mark.parametrize("mobile", [True, False])
@pytest.mark.parametrize("active_tab", ["today", "next"])
def test_project_filter_is_visible_and_removable_on_each_tab(view, active_tab, nav, mobile):
    view.state.selected_nav = nav
    view.state.is_mobile = mobile
    view.state.selected_projects = {view.state.projects[0].id}
    view._on_filter_change(active_tab)
    view.build()
    assert view._section_header.visible and view._project_filters.visible
    assert view._filter_toggle.controls == [view._today_chip, view._next_chip]
    assert view._filter_row.visible == (nav == NavItem.TODAY)
    selected, = view._project_filters.controls
    assert isinstance(selected, SelectedProject)
    assert selected.controls[1].value == view.state.projects[0].name
    selected.controls[-1].on_click(None)
    assert not view.state.selected_projects
    assert not view._project_filters.visible and view.state.selected_nav == nav
    assert view.state.task_filter.value == active_tab


def test_typing_keeps_input_row_full_width(view):
    controls = view.build().controls
    assert controls[0].controls == [view.task_input, view.submit_btn]
    assert not view._capture_options.visible
    view.task_input.value = "Example"
    view._on_change(None)
    assert view._capture_options.visible
    assert view.details_btn in view._quick_chips.controls
    view.task_input.value += " text"
    view._on_change(None)
    view.page.update.assert_called_once_with(view._capture_options)
    view.task_input.value = " "
    view._on_change(None)
    assert not view._capture_options.visible and view.page.update.call_count == 2


async def test_scroll_appends_once_per_extent_and_releases_rows(view):
    today = date.today()
    tasks = [Task(str(i), 0, 0, None, today, id=i) for i in range(view._BATCH * 2)]
    tasks[0].due_date -= timedelta(days=1)
    view.service.get_filtered_tasks.return_value = (tasks, [Task("Done", 0, 0, None, today)])
    await view._refresh_async()
    assert len(view.overdue_list.controls) == 1
    assert len(view.task_list.controls) == view._BATCH - 1
    first = view.task_list.controls[0]
    event = Mock(control=view._viewport, extent_after=30, viewport_dimension=600, max_scroll_extent=900)
    await view._on_scroll(event)
    await view._on_scroll(event)
    assert view.task_list.controls[0] is first
    assert [row.data for row in view.task_list.controls] == list(range(1, len(tasks)))
    assert not view._done_section.visible
    event.max_scroll_extent += 1000
    await view._on_scroll(event)
    assert view._done_section.visible and len(view.done_list.controls) == 1
    view.release()
    await view._on_scroll(event)
    assert not any(group.controls for group in (view.overdue_list, view.task_list, view.done_list))


async def test_empty_done_section_is_hidden_and_filter_can_be_cleared(view):
    view.state.selected_projects = {"work"}
    await view._refresh_async()
    selected, = view._project_filters.controls
    assert selected.controls[1].value == "Work"
    assert not view._done_section.visible
    selected.controls[-1].on_click(None)
    assert not view.state.selected_projects


def test_navigation_drops_hidden_project_filter(view):
    view.state.selected_projects = {"work"}
    nav = NavigationManager(view.page,view.state)
    nav.select_nav(NavItem.TODAY)
    assert not view.state.selected_projects


@pytest.mark.parametrize(("nav", "page"), [
    (NavItem.CALENDAR, PageType.TASKS), (NavItem.NOTES, PageType.NOTES),
    (NavItem.UNASSIGNED, PageType.TASKS), (NavItem.TODAY, PageType.STATS),
])
def test_project_opens_task_list_from_views_that_cannot_filter(view, nav, page):
    view.state.selected_nav, view.state.current_page = nav, page
    NavigationManager(view.page, view.state).toggle_project("work")
    assert (view.state.selected_nav, view.state.current_page) == (NavItem.PROJECTS, PageType.TASKS)
    assert view.state.selected_projects == {"work"}


def test_mobile_task_keeps_direct_play_and_project_assignment(view):
    task = Task("Example",0,900,None,date.today(),id=1)
    tile = TaskTile(task,False,view.state).build()
    row, metadata = tile.content.controls
    _, project, summary = metadata.controls
    assert "15 min" in summary.value
    assert any(isinstance(c,ft.IconButton) and c.icon == ft.Icons.PLAY_ARROW for c in row.controls)
    assert project.on_click is not None


def test_stop_is_an_explicit_button_and_short_time_is_visible():
    handler = Mock()
    widget = TimerWidget(handler)
    assert isinstance(widget, ft.Stack) and widget.controls == [widget.movable]
    assert widget.stop_button.on_click is handler
    assert widget.stop_button.icon == ft.Icons.STOP
    assert TimeFormatter.seconds_to_display(20) == "20 s"


def test_timer_retains_native_position_across_ticks_and_restart():
    widget = TimerWidget(Mock())
    widget.movable.x, widget.movable.y = 48, 120
    surface = widget.movable
    widget.start("First task")
    widget.update_time(65)
    assert widget.display.value == "01:05"
    widget.stop()
    assert not widget.visible
    widget.start("Second task")
    assert widget.visible and widget.task_text.value == "Second task"
    assert widget.movable is surface
    assert (surface.x, surface.y) == (48, 120)
    assert surface.haptic and surface.long_press_duration == 0.5
    assert (surface.left, surface.top, surface.right, surface.bottom) == (0, 0, 0, 0)


def test_timer_tick_only_updates_text():
    from services.timer import TimerService
    from ui.timer_controller import TimerController

    widget = TimerWidget(Mock())
    widget.display.update = Mock()
    widget.update = Mock()
    controller = TimerController(Mock(), TimerService(), Mock(), widget)
    try:
        controller._on_tick(125)
        assert widget.display.value == "02:05"
        widget.display.update.assert_called_once_with()
        widget.update.assert_not_called()
    finally:
        controller.cleanup()
