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


async def test_restored_task_rejects_legacy_foreground_buttons(services):
    svc = NotificationService()
    task = await TrebnicAPI(services).add_task("Original", due_date=date.today())
    payload = svc._task_nudge_payload(task, date.today())
    del payload["action_token"]
    await db.import_all([], [{"id": task.id, "title": "Replacement", "due_date": date.today().isoformat()}], [], [], {})
    for generation in (None, payload["data_generation"], db.data_generation):
        legacy = {**payload, "data_generation": generation}
        for action in ("task_done", "task_postpone_1d"):
            assert await svc.handle_task_notification_action(action, task.id, legacy) == "noop"
    row = await db.load_task_by_id(task.id)
    assert row["title"] == "Replacement" and not row["is_done"] and row["due_date"] == date.today()


async def test_repeated_foreground_postpone_and_fresh_reminder(services, monkeypatch):
    svc = NotificationService()
    monkeypatch.setattr(svc, "_headless_actions", False)
    due = date.today()
    task = await TrebnicAPI(services).add_task("Reminder", estimated_seconds=600, due_date=due)
    for count in (1, 2):
        payload = svc._task_nudge_payload(task, due)
        legacy = {key: value for key, value in payload.items() if key != "action_token"}
        for _ in range(2):
            assert await svc.handle_task_notification_action("task_postpone_1d", task.id, legacy) == "noop"
        results = await asyncio.gather(*(svc.handle_task_notification_action(
            "task_postpone_1d", task.id, payload) for _ in range(2)))
        assert sorted(results) == ["applied", "postponed"]
        task = services.state.get_task_by_id(task.id)
        assert task.due_date == due + timedelta(days=count)
        assert task.postponements == count


async def test_notifications_advance_both_identical_weekly_series(services):
    api = TrebnicAPI(services)
    due = date.today()
    tasks = [await api.add_task("Weekly review", due_date=due) for _ in range(2)]
    taps = []
    for task in tasks:
        await api.set_recurrence(task, RecurrenceFrequency.WEEKS)
        assert task.due_date == due
        taps.append(event(task, "task_done"))
    svc = NotificationService()

    async def foreground():
        return await svc.handle_task_notification_action("task_done", tasks[0].id, json.loads(taps[0]["payload"]))

    assert await asyncio.gather(foreground(), apply_action(taps[1])) == ["done", "done"]
    assert await asyncio.gather(foreground(), apply_action(taps[1])) == ["applied", "applied"]
    rows = await db.load_tasks()
    pending = [row for row in rows if not row["is_done"]]
    assert len(rows) == 4 and len(pending) == 2
    assert {row["series_id"] for row in pending} == {task.series_id for task in tasks}
    assert len({row["series_id"] for row in pending}) == 2
    assert all(row["due_date"] == due + timedelta(weeks=1) for row in pending)


async def test_series_survive_restore_copy_and_deletion(services):
    api = TrebnicAPI(services)
    first, second = [await api.add_task("Shared title", due_date=date.today()) for _ in range(2)]
    for task in (first, second):
        await api.set_recurrence(task, RecurrenceFrequency.WEEKS)
    await api.complete_task(first)
    child, = [row for row in await db.load_tasks() if row["id"] not in (first.id, second.id)]
    duplicate = await services.task.duplicate_task(second)
    assert len({first.series_id, second.series_id, duplicate.series_id}) == 3
    backup = await db.export_all()
    await db.import_all(**{k: backup[k] for k in ("projects", "tasks", "time_entries", "daily_notes", "settings")})
    assert (await db.load_task_by_id(child["id"]))["series_id"] == first.series_id
    assert await services.task.delete_all_recurring_tasks(first) == 2
    assert {row["id"] for row in await db.load_tasks()} == {second.id, duplicate.id}


async def test_protected_notification_requires_an_unlocked_foreground(services, monkeypatch):
    from registry import Services, registry
    from services.crypto import ENCRYPTED_PREFIX, crypto

    monkeypatch.setattr(NotificationService, "_instance", None)
    svc = NotificationService()
    registry.register(Services.CRYPTO, crypto)
    key = bytes(range(32))
    crypto.set_key(key)
    try:
        await db.set_setting("encryption_enabled", True)
        task = await TrebnicAPI(services).add_task("Private reminder", due_date=date.today())
        tap = event(task, "task_done")
        payload = json.loads(tap["payload"])
        assert await apply_action(tap) == "locked"
        crypto.lock()
        assert await svc.handle_task_notification_action("task_done", task.id, payload) == "locked"
        assert not (await db.load_task_by_id(task.id))["is_done"]
        crypto.set_key(key)
        assert await svc.handle_task_notification_action("task_done", task.id, payload) == "done"
        async with db._get_connection() as conn:
            row, = await conn.execute_fetchall("SELECT title FROM tasks WHERE id=?", (task.id,))
        assert row["title"].startswith(ENCRYPTED_PREFIX)
        assert crypto.decrypt_field(row["title"]) == "Private reminder"
    finally:
        crypto.lock()
