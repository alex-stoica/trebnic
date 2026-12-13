import asyncio
from datetime import date, timedelta
from unittest.mock import Mock

import pytest

from api import TrebnicAPI
from database import db
from database.helpers import TaskEditConflict
from ui.dialogs.task_details import TaskDetailsPanel


async def test_rename_from_open_list_preserves_new_note_and_status(services):
    api = TrebnicAPI(services)
    task = await api.add_task("First")
    stale, = await api.get_tasks()
    await api.add_task_note(task, "Keep")
    await api.complete_task(task)
    await api.rename_task(stale, "Second")
    row = await db.load_task_by_id(task.id)
    assert row["is_done"] and row["completed_at"] and row["notes"] == "Keep"
    assert stale.title == task.title == "Second"
    assert stale.notes == task.notes == "Keep"
    assert stale.completed_at == task.completed_at == row["completed_at"]


async def test_parallel_appends_merge_into_current_notes(services):
    api = TrebnicAPI(services)
    task = await api.add_task("Writes")
    await api.add_task_note(task, "Initial")
    copies = [(await api.get_tasks())[0] for _ in range(3)]
    await asyncio.gather(*(api.add_task_note(copy, f"Entry {i}") for i, copy in enumerate(copies)))
    notes = (await db.load_task_by_id(task.id))["notes"].split("\n\n")
    assert notes[0] == "Initial"
    assert sorted(notes[1:]) == ["Entry 0", "Entry 1", "Entry 2"]


async def test_open_form_merges_unchanged_fields_and_reports_a_conflict(services):
    api = TrebnicAPI(services)
    task = await api.add_task("First")
    panel = TaskDetailsPanel(Mock(), services.state, services.task, task, Mock())
    await api.add_task_note(task, "New from API")
    panel.title.value = "Second"
    await panel.save(None)
    assert not panel.error.visible
    assert (await db.load_task_by_id(task.id))["notes"] == "New from API"
    panel = TaskDetailsPanel(Mock(), services.state, services.task, task, Mock())
    panel.notes.value = "Replace"
    panel.title.value = "Unsaved"
    await api.add_task_note(task, "Concurrent")
    await panel.save(None)
    assert panel.error.visible and not panel.save_button.disabled
    assert panel.notes.value == "Replace"
    row = await db.load_task_by_id(task.id)
    assert row["notes"] == "New from API\n\nConcurrent" and row["title"] == "Second"
    panel.page.pop_dialog.assert_not_called()


async def test_stale_date_conflicts_without_charging_an_extra_postponement(services):
    api = TrebnicAPI(services)
    day = date.today()
    task = await api.add_task("Dated", due_date=day, estimated_seconds=3600)
    stale, = await api.get_tasks()
    await api.set_due_date(task, day + timedelta(days=1))
    with pytest.raises(TaskEditConflict):
        await api.set_due_date(stale, day + timedelta(days=2))
    row = await db.load_task_by_id(task.id)
    assert row["postponements"] == 1 and row["due_date"] == day + timedelta(days=1)
    await api.complete_task(stale)
    assert not services.state.tasks and [item.id for item in services.state.done_tasks] == [task.id]
