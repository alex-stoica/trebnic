from datetime import UTC, date, datetime, time
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from database import db
from ui.helpers import picker_date
from ui.pages.task_view import TasksView
from ui.pages.time_entries_view import TimeEntriesView


class BucharestInstant(datetime):
    def astimezone(self, tz=None):
        return super().astimezone(tz or ZoneInfo("Europe/Bucharest"))


@pytest.mark.parametrize(("month", "utc_hour"), [(1, 22), (7, 21)])
async def test_quick_capture_saves_bucharest_calendar_day(services, month, utc_hour):
    selected = date(date.today().year + 1, month, 17)
    instant = BucharestInstant(selected.year, month, 16, utc_hour, tzinfo=UTC)
    page = Mock(overlay=[])
    view = TasksView(page, services.state, services.task, Mock())
    view.build()
    view._set_quick_due("custom")
    picker = page.overlay[-1]
    picker.value = instant
    picker.on_change(Mock(control=picker))
    view.task_input.value = "Call"
    await view.submit_btn.on_click(None)
    row, = await db.load_tasks()
    assert row["due_date"] == selected


async def test_time_editor_displays_and_saves_picked_dates_and_times(services):
    task = await services.task.add_task("Plan")
    page = Mock(overlay=[])
    view = TimeEntriesView(page, services.state, services.task, services.time_entry, Mock(), Mock())
    view.open_entry_editor(task_id=task.id)
    dialog = page.show_dialog.call_args.args[0]
    start, end = dialog.content.content.controls[:2]
    for row, hour in [(start, 9), (end, 10)]:
        date_button, time_button = row.controls[1].controls
        date_button.on_click(None)
        picker = page.overlay[-1]
        picker.value = BucharestInstant.fromisoformat("2025-03-30T21:00:00+00:00")
        picker.on_change(Mock(control=picker))
        assert date_button.content == date(2025, 3, 31).strftime("%b %d, %Y")
        time_button.on_click(None)
        picker = page.overlay[-1]
        picker.value = time(hour, 15)
        picker.on_change(Mock(control=picker))
        assert time_button.content == f"{hour:02}:15"
    await dialog.actions[-1].on_click(None)
    entry, = await services.time_entry.load_time_entries_for_task(task.id)
    assert entry.start_time == datetime(2025, 3, 31, 9, 15)
    assert entry.end_time == datetime(2025, 3, 31, 10, 15)


def test_picker_preserves_plain_dates_and_naive_datetimes():
    selected = date(2025, 10, 26)
    assert picker_date(selected) == selected
    assert picker_date(datetime.combine(selected, time())) == selected
