from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, Mock

import pytest
from api import TrebnicAPI
from config import NavItem
from database import db
from models.entities import Task
from services.notification_service import NotificationService
from services.scoring import completion_points
from ui.dialogs.task_details import TaskDetailsPanel


@pytest.mark.parametrize("was_reading", [False, True])
async def test_reversing_reading_switch_keeps_schedule_draft(services, was_reading):
    due = date.today() + timedelta(days=7)
    task = await TrebnicAPI(services).add_task("Book club", due_date=due)
    await services.task.update_task_details(
        task, title=task.title, estimated_seconds=0, due_date=due, project_id=None, notes="",
        recurrent=True, frequency="weeks", interval=2, weekdays=[1, 4], from_completion=True,
        until=None, reminder_time="09:00", reminder_weekdays=[1], reading=was_reading,
    )
    series, since = task.series_id, task.reading_since
    panel = TaskDetailsPanel(Mock(), services.state, services.task, task, Mock())
    panel.set_date(due - timedelta(days=1))
    due_label = panel.due_button.content
    panel.reminder.value = "12:45"
    panel.reminder_days[4].value = True
    for value in (not was_reading, was_reading):
        panel.reading.value = value
        panel.change_reading(None)
        if value and not was_reading:
            assert panel.due is None and not panel.repeat.value and not panel.reminder.value
            assert not any(day.value for day in panel.reminder_days)
    assert panel.recurrence_fields.visible
    assert panel.due_button.content == due_label
    await panel.save(None)
    assert not panel.error.visible
    saved = Task.from_dict(await db.load_task_by_id(task.id))
    assert saved.due_date == due - timedelta(days=1)
    assert saved.recurrent and saved.recurrence_interval == 2 and saved.recurrence_from_completion
    assert saved.recurrence_weekdays == [1, 4] and saved.series_id == series
    assert saved.reminder_time == "12:45" and saved.reminder_weekdays == [1, 4]
    assert saved.reading_since == since


async def test_convert_overdue_book_and_keep_its_history(services):
    api = TrebnicAPI(services)
    yesterday = date.today() - timedelta(days=1)
    book = await api.add_task("Book", project_id="work", due_date=yesterday - timedelta(days=1), estimated_seconds=18000)
    await services.task.set_task_due_date(book, yesterday)
    await api.log_time(book, 600)
    reward = completion_points(book)
    other = await api.add_task("Appointment", due_date=yesterday)
    panel = TaskDetailsPanel(Mock(), services.state, services.task, book, Mock())
    panel.reading.value = True
    panel.change_reading(None)
    assert panel.due is None and not panel.repeat.value and not panel.reminder.value
    await panel.save(None)
    row = await db.load_task_by_id(book.id)
    assert row["due_date"] is None and row["reading_since"]
    assert row["spent_seconds"] == 600 and row["postponements"] == 1
    assert completion_points(Task.from_dict(row)) == reward
    today, _ = await services.task.get_filtered_tasks(nav=NavItem.TODAY)
    assert other.id in {task.id for task in today} and book.id not in {task.id for task in today}
    project, _ = await services.task.get_filtered_tasks(nav=NavItem.PROJECTS, project_ids=["work"])
    assert book.id in {task.id for task in project}
    backup = await db.export_all()
    await db.import_all(**{key: backup[key] for key in ("projects", "tasks", "time_entries", "daily_notes", "settings")})
    assert (await db.load_task_by_id(book.id))["reading_since"] == row["reading_since"]
    await services.task.set_task_due_date(book, yesterday)
    today, _ = await services.task.get_filtered_tasks(nav=NavItem.TODAY)
    assert book.id in {task.id for task in today}


async def test_weekly_invitation_resets_after_reading_any_book(services, monkeypatch):
    api = TrebnicAPI(services)
    start = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0) - timedelta(days=10)
    books = [await api.add_task(name) for name in ("First", "Second")]
    for book in books:
        book.reading_since = start.isoformat()
        await services.task.persist_task(book)
    svc = NotificationService()
    state = services.state
    state.notifications_enabled = True
    state.quiet_hours_start = state.quiet_hours_end = None
    native = AsyncMock(return_value=True)
    deliver = AsyncMock()
    monkeypatch.setattr(svc, "_schedule_extension_notification", native)
    monkeypatch.setattr(svc, "_deliver_immediate", deliver)
    monkeypatch.setattr(svc, "_is_app_locked", lambda: False)
    monkeypatch.setattr(svc, "_is_in_quiet_hours", lambda: False)
    monkeypatch.setattr(svc, "reschedule_digests", AsyncMock())
    await svc._reading_reminder(state, start, schedule=True)
    first = native.call_args.kwargs
    assert first["scheduled_time"] == (start + timedelta(days=7)).replace(hour=18)
    assert first["task_id"] == books[0].id
    assert {action["id"] for action in first["actions"]} == {"reading_start", "reading_later", "reading_stop"}
    session = start + timedelta(days=4)
    await api.log_time(books[1], 600, ended_at=session)
    await svc._reading_reminder(state, session, schedule=True)
    next_slot = native.call_args.kwargs["scheduled_time"]
    assert next_slot == (session + timedelta(days=7)).replace(hour=18)
    await svc._reading_reminder(state, first["scheduled_time"], schedule=False)
    deliver.assert_not_awaited()
    await svc._reading_reminder(state, next_slot, schedule=False)
    await svc._reading_reminder(state, next_slot + timedelta(days=1), schedule=False)
    deliver.assert_awaited_once()
    await svc.change_reading_suggestions(state, "reading_later")
    assert datetime.fromisoformat(await db.get_setting("reading_suggestion_at")) >= datetime.now() + timedelta(days=14, seconds=-1)
    await svc.change_reading_suggestions(state, "reading_stop")
    native.reset_mock()
    await svc._reading_reminder(state, next_slot, schedule=True)
    native.assert_not_awaited()
    assert await db.get_setting("reading_suggestions_enabled") is False
