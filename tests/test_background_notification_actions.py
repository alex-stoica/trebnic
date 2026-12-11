import asyncio
import json
from datetime import date, datetime, timedelta
from uuid import uuid4

from api import TrebnicAPI
from config import RecurrenceFrequency
from database import db
from models.entities import TimeEntry
from services.notification_actions import apply_action
from services.notification_service import NotificationService


def event(task, action):
    return {"action_id": action, "response_type": "selectedNotificationAction",
            "payload": json.dumps({"task_id": task.id, "data_generation": db.data_generation,
                                   "due_date": task.due_date.isoformat(), "action_token": uuid4().hex})}


async def test_two_deliveries_postpone_only_once(services):
    task = await TrebnicAPI(services).add_task("postpone", estimated_seconds=600, due_date=date.today())
    tap = event(task, "task_postpone_1d")
    assert sorted(await asyncio.gather(apply_action(tap), apply_action(tap))) == ["applied", "postponed"]
    row = await db.load_task_by_id(task.id)
    assert row["due_date"] == date.today() + timedelta(days=1)
    assert row["postponements"] == 1
    result = await NotificationService().handle_task_notification_action(
        tap["action_id"], task.id, json.loads(tap["payload"]))
    assert result == "applied"
    assert (await db.load_task_by_id(task.id))["postponements"] == 1
    assert await apply_action(event(task, "task_done")) == "noop"


async def test_done_banks_orphaned_time_and_continues_series_once(services):
    api = TrebnicAPI(services)
    task = await api.add_task("recurring", due_date=date.today())
    await api.set_recurrence(task, RecurrenceFrequency.DAYS)
    start = datetime.now() - timedelta(days=1)
    await services.time_entry.save_time_entry(TimeEntry(task_id=task.id, start_time=start,
                                               heartbeat_at=start + timedelta(minutes=5)))
    tap = event(task, "task_done")
    assert await apply_action(tap) == "done"
    assert await apply_action(tap) == "applied"
    rows = await db.load_tasks()
    assert len(rows) == 2
    assert (await db.load_task_by_id(task.id))["spent_seconds"] == 300
    assert (await db.load_task_by_id(task.id))["is_done"]
    assert next(r for r in rows if r["id"] != task.id)["due_date"] == date.today() + timedelta(days=1)


async def test_old_action_after_restore_and_encrypted_profile(services):
    task = await TrebnicAPI(services).add_task("original", due_date=date.today())
    tap = event(task, "task_done")
    await db.set_setting("encryption_enabled", True)
    assert await apply_action(tap) == "locked"
    await db.set_setting("encryption_enabled", False)
    await db.import_all([], [{"id": task.id, "title": "replacement", "due_date": date.today().isoformat()}], [], [], {})
    assert await apply_action(tap) == "noop"
    assert not (await db.load_task_by_id(task.id))["is_done"]


async def test_malformed_and_legacy_actions_leave_task_pending(services):
    task = await TrebnicAPI(services).add_task("legacy", due_date=date.today())
    tap = event(task, "task_done")
    for payload in ("", "null", json.dumps({"task_id": task.id})):
        assert await apply_action({**tap, "payload": payload}) == "noop"
    assert not (await db.load_task_by_id(task.id))["is_done"]


async def test_button_routing(services):
    svc = NotificationService()
    try:
        svc._headless_actions = True
        assert [a["shows_user_interface"] for a in svc._task_nudge_actions()] == [False, False, True]
        assert [a["shows_user_interface"] for a in svc._inactivity_actions()] == [True, False, True]
    finally:
        svc._headless_actions = False
