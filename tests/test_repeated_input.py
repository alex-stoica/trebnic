import asyncio
from unittest.mock import AsyncMock, Mock

from database import DatabaseError, db
from ui.pages.task_view import TasksView
from ui.pages.time_entries_view import TimeEntriesView


async def test_quick_add_from_keyboard_and_button_is_one_submission(services):
    view = TasksView(Mock(), services.state, services.task, Mock())
    view.build()
    view.task_input.value = "Read a chapter"
    await asyncio.gather(view.task_input.on_submit(None), view.submit_btn.on_click(None))
    assert [r["title"] for r in await db.load_tasks()].count("Read a chapter") == 1
    assert view.task_input.value == ""
    view.task_input.value = "Read a chapter"
    await view.submit_btn.on_click(None)
    assert [r["title"] for r in await db.load_tasks()].count("Read a chapter") == 2


async def test_quick_add_retries_and_preserves_new_draft(services, monkeypatch):
    view = TasksView(Mock(), services.state, services.task, Mock())
    view.build()
    view.task_input.value = "First"
    add = services.task.add_task
    monkeypatch.setattr(services.task, "add_task", AsyncMock(side_effect=DatabaseError("write failed")))
    await view.submit_btn.on_click(None)
    assert view.task_input.value == "First" and not view.submit_btn.disabled

    async def add_while_typing(**kwargs):
        view.task_input.value = "Next"
        return await add(**kwargs)

    monkeypatch.setattr(services.task, "add_task", add_while_typing)
    await view.task_input.on_submit(None)
    assert view.task_input.value == "Next"
    assert sum(row["title"] == "First" for row in await db.load_tasks()) == 1


async def test_manual_entry_save_only_once_per_dialog_after_retry(services, monkeypatch):
    task = await services.task.add_task("Practice")
    page = Mock()
    view = TimeEntriesView(page, services.state, services.task, services.time_entry, Mock(), Mock())
    view.open_entry_editor(task_id=task.id)
    dialog = page.show_dialog.call_args.args[0]
    save = dialog.actions[-1]
    write = services.time_entry.add_manual_entry
    monkeypatch.setattr(services.time_entry, "add_manual_entry", AsyncMock(side_effect=DatabaseError("write failed")))
    await save.on_click(None)
    page.pop_dialog.assert_not_called()
    assert not save.disabled and not dialog.content.disabled
    monkeypatch.setattr(services.time_entry, "add_manual_entry", write)
    await asyncio.gather(save.on_click(None), save.on_click(None))
    await save.on_click(None)
    page.pop_dialog.assert_called_once()
    entries = await services.time_entry.load_time_entries_for_task(task.id)
    assert len(entries) == 1
    assert (await db.load_task_by_id(task.id))["spent_seconds"] == entries[0].duration_seconds > 0


async def test_cancelled_time_dialog_ignores_late_taps(services):
    first = await services.task.add_task("First")
    second = await services.task.add_task("Second")
    page = Mock()
    view = TimeEntriesView(page, services.state, services.task, services.time_entry, Mock(), Mock())
    view.open_entry_editor(task_id=first.id)
    cancel, save = page.show_dialog.call_args.args[0].actions
    await cancel.on_click(None)
    view.open_entry_editor(task_id=second.id)
    await save.on_click(None)
    await cancel.on_click(None)
    page.pop_dialog.assert_called_once()
    assert not await services.time_entry.load_time_entries_for_task(first.id)
    await page.show_dialog.call_args.args[0].actions[-1].on_click(None)
    assert len(await services.time_entry.load_time_entries_for_task(second.id)) == 1
