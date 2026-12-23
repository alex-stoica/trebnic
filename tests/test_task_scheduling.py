import json
from datetime import date, datetime, timedelta
from unittest.mock import Mock

import pytest

from api import TrebnicAPI
from config import NavItem, RecurrenceFrequency
from database import db
from events import AppEvent, event_bus
from i18n import t
from models.entities import Task
from services.claude_service import ClaudeService
from services.notification_service import NotificationBackend, NotificationService
from ui.components.task_tile import TaskTile


def has_postpone(task, state):
    menu = TaskTile(task, False, state)._menu()
    return any(item.content and item.content.content.controls[1].value == t("postpone_by_1_day")
               for item in menu.items)


async def test_postpone_unsaved_task_preserves_undated_reading(services):
    task = Task("Book", 0, 0, None, None, reading_since=datetime.now().isoformat())
    assert await services.task.postpone_task(task) is None and task.id is None
    task.reading_since = None
    assert await services.task.postpone_task(task) == date.today() + timedelta(days=1)
    assert (await db.load_task_by_id(task.id))["due_date"] == task.due_date


async def test_reading_postponement_uses_saved_deadline(services):
    api = TrebnicAPI(services)
    today = date.today()
    task = await api.add_task("Book", due_date=today)
    stale, = await api.get_tasks()
    task.reading_since = datetime.now().isoformat()
    task.due_date = None
    await services.task.persist_task(task)
    changed = Mock()
    event_bus.subscribe(AppEvent.TASK_POSTPONED, changed)

    assert not has_postpone(task, services.state)
    assert await api.postpone_task(stale) is None
    assert stale.reading_since == task.reading_since and stale.due_date is None
    result, action = await ClaudeService(api)._dispatch("postpone_task", {"task_id": task.id}, services.state)
    assert json.loads(result) == {"unchanged": t("reading_without_deadline")} and action is None
    assert (await db.load_task_by_id(task.id))["due_date"] is None
    changed.assert_not_called()

    await api.set_due_date(task, today)
    assert has_postpone(task, services.state)
    assert await api.postpone_task(task) == today + timedelta(days=1)
    changed.assert_called_once_with(task)


async def test_postponed_recurrence_visible_on_actual_due_date(services):
    api = TrebnicAPI(services)
    today = date.today()
    yesterday = today - timedelta(days=1)
    task = await api.add_task("Weekly")
    await api.set_recurrence(task, RecurrenceFrequency.WEEKS, weekdays=[yesterday.weekday()])
    await api.set_due_date(task, yesterday)
    pending, _ = await services.task.get_filtered_tasks(nav=NavItem.TODAY)
    assert task.id in {item.id for item in pending}
    assert await api.postpone_task(task) == today + timedelta(days=1)
    await api.set_due_date(task, today)
    pending, _ = await services.task.get_filtered_tasks(nav=NavItem.TODAY)
    assert [item.id for item in pending] == [task.id]
    assert pending[0].recurrence_weekdays == [yesterday.weekday()]


@pytest.mark.parametrize("stale,action,expected", [
    ("completed", "task_done", "noop"),
    ("deleted", "task_postpone_1d", "missing"),
    ("undated_reading", "task_postpone_1d", "noop"),
])
async def test_stale_notification_preserves_other_task_alarms(services, monkeypatch, stale, action, expected):
    monkeypatch.setattr(NotificationService, "_instance", None)
    svc = NotificationService()
    svc._backend = NotificationBackend.FLET_EXTENSION
    svc._get_state = lambda: services.state
    svc._running = True
    workers = []
    svc._schedule_async = workers.append
    services.state.notifications_enabled = services.state.task_nudges_enabled = True
    alarms = {}

    async def schedule(*args, **kwargs):
        payload = kwargs.get("payload") or {}
        if payload.get("kind") == "task_nudge":
            alarms[args[0]] = payload["task_id"]
        return True

    async def inventory():
        return set(alarms)

    monkeypatch.setattr(svc, "_present_alarm_ids", inventory)

    async def cancel(notification_id):
        alarms.pop(notification_id, None)

    monkeypatch.setattr(svc, "_schedule_extension_notification", schedule)
    monkeypatch.setattr(svc, "_cancel_extension_notification", cancel)
    api = TrebnicAPI(services)
    former = await api.add_task("Former", due_date=date.today())
    payload = json.loads(svc._encode_payload(former.id, svc._task_nudge_payload(former, date.today())))
    other = await api.add_task("Other", due_date=date.today())
    await svc._schedule_android_task_nudges(services.state)
    assert set(alarms.values()) == {former.id, other.id}
    if stale == "completed":
        await api.complete_task(former)
    elif stale == "deleted":
        await api.delete_task(former)
    else:
        former.reading_since = datetime.now().isoformat()
        former.due_date = None
        await services.task.persist_task(former)

    assert await svc.handle_task_notification_action(action, former.id, db.data_generation, payload) == expected
    assert other.id in alarms.values()
    worker, = workers
    await worker()
    assert set(alarms.values()) == {other.id}
    if stale == "undated_reading":
        assert (await db.load_task_by_id(former.id))["due_date"] is None
