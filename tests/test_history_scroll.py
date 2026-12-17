from datetime import date, datetime, timedelta
from unittest.mock import Mock
import flet as ft
import pytest
import i18n
from database import db
from models.entities import AppState, Task
from ui.pages.calendar_view import CalendarView
from ui.pages.task_view import TasksView


def test_busy_day_uses_bounded_scroll_and_actual_completion_day():
    today = date.today()
    state = AppState()
    state.is_mobile = True
    state.done_tasks = [Task(f"Done {n}", 0, 0, None, today - timedelta(days=1),
                            id=n, completed_at=datetime.now()) for n in range(80)]
    view = CalendarView(Mock(), state, Mock(), Mock())
    assert len(view._get_tasks_for_date(today)[1]) == 80
    assert not view._get_tasks_for_date(today - timedelta(days=1))[1]
    day = view._create_day_column(today, today, True)
    viewport = day.content.controls[1]
    assert viewport.expand and isinstance(viewport.content, ft.ListView)
    assert len(viewport.content.controls) == 80
    assert viewport.on_click is None  # Dragging history must not open the notes dialog.
    root = view.build()
    assert root.expand and root.controls[1].content.vertical_alignment == ft.CrossAxisAlignment.STRETCH


def test_task_history_has_one_expanding_scroll_viewport():
    state = AppState()
    view = TasksView(Mock(), state, Mock(), Mock())
    view.done_list.controls = [ft.Text(f"Done {i}") for i in range(80)]
    root = view.build()
    assert root.expand and root.scroll == ft.ScrollMode.AUTO
    assert view._done_section.visible
    assert view.done_list.scroll is None


@pytest.mark.parametrize("language", ["en", "ro"])
@pytest.mark.parametrize("mobile", [True, False])
def test_calendar_matches_history_status_and_navigation_range(monkeypatch, language, mobile):
    monkeypatch.setattr(i18n, "_current_language", language)
    state = AppState(is_mobile=mobile)
    view = CalendarView(Mock(), state, Mock(), Mock())
    task = Task("Example", 0, 0, None, date.today(), is_failed=True)
    failed = view._create_chip(task, is_done=True).content
    task.is_failed = False
    completed = view._create_chip(task, is_done=True).content
    assert failed.value == f"{i18n.t('score_failed')} · Example" and completed.value == task.title
    buttons = view.build().controls[0].controls[-1].controls
    assert [button.tooltip for button in buttons] == [i18n.t(key) for key in
        (("previous_four_days", "next_four_days") if mobile else ("previous_week", "next_week"))]
    start, _ = view.get_visible_range()
    buttons[1].on_click(None)
    assert (view.get_visible_range()[0] - start).days == (4 if mobile else 7)


async def test_calendar_window_uses_completion_and_legacy_due_dates(services):
    start = date(2026, 1, 30)
    end = start + timedelta(days=3)
    after = end + timedelta(days=1)
    for title, due, done, completed in [
        ("start", start, False, None),
        ("outside", after, False, None),
        ("moved", after, True, datetime.combine(end, datetime.max.time())),
        ("outside done", start, True, datetime.combine(after, datetime.min.time())),
        ("legacy", end, True, None),
    ]:
        task = Task(title, 0, 0, None, due, completed_at=completed)
        await db.save_task(task.to_dict(is_done=done))
    window = await services.task.get_calendar_tasks(start, end)
    assert set(window) == {start, end}
    assert [task.title for task in window[start][0]] == ["start"]
    assert {task.title for task in window[end][1]} == {"moved", "legacy"}
