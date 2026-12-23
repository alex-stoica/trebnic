import asyncio
import json
from datetime import date, time, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from flet import PagePlatform

from api import TrebnicAPI
from app import TrebnicApp
from database import DatabaseError, db
from events import AppEvent, event_bus
from i18n import t
from services import notification_service as notifications
from services.notification_service import FletAndroidNotifications, NotificationBackend, NotificationService


async def test_restore_cancels_local_alarms_and_ignores_old_taps(services, monkeypatch):
    import app

    monkeypatch.setattr(NotificationService, "_instance", None)
    api = TrebnicAPI(services)
    old = await api.add_task("Original", due_date=date.today() + timedelta(days=1))
    old.reminder_time = "12:30"
    await services.task.persist_task(old)
    svc = NotificationService()
    native = AsyncMock(side_effect=lambda **kw: "[]" if kw["method_name"].startswith("get_") else "ok")
    monkeypatch.setattr(FletAndroidNotifications, "_invoke_method", native)
    monkeypatch.setattr(app, "notification_service", svc)
    svc.inject_dependencies(SimpleNamespace(platform=PagePlatform.ANDROID), Mock(), lambda: services.state)
    await svc._schedule_custom_reminders()
    alarm = native.call_args.kwargs["arguments"]
    old_payload = json.loads(alarm["payload"])
    snapshot = await db.export_all()
    assert "custom_reminder_alarm_ids" not in snapshot["settings"]
    snapshot["tasks"][0]["title"] = "Restored"
    snapshot["settings"].update(notifications_enabled=False, custom_reminder_alarm_ids=[8888888],
                                inactivity_alarm_ids=[7777777], local_data_generation=99, local_alarm_generation=1)
    await db.set_setting("inactivity_alarm_ids", [9999999])
    queued = []
    view = SimpleNamespace(page=SimpleNamespace(run_task=queued.append, update=Mock()), snack=Mock(),
                           service=services.task, nav_manager=Mock(), state=services.state)
    event_bus.subscribe(AppEvent.NOTIFICATION_TAPPED, lambda data: TrebnicApp._on_notification_tapped(view, data))

    def tap(payload, action):
        return svc._on_notification_tapped(SimpleNamespace(data=json.dumps({"payload": json.dumps(payload), "action_id": action})))

    for action in ("task_done", "task_start", "task_complete_with_time", "task_cancel"):
        queued.append(tap(old_payload, action))
    await db.import_all(**{k: snapshot[k] for k in ("projects", "tasks", "time_entries", "daily_notes", "settings")})
    await services.task.reload_state_async()
    assert db.data_generation == old_payload["data_generation"] + 1
    for dispatch in queued:
        await dispatch
    queued.clear()
    for legacy in (old_payload, {"task_id": old.id}):
        await tap(legacy, "task_done")
        await tap(legacy, "task_postpone_1d")
        await tap(legacy, "open_task")
    assert not queued
    row = await db.load_task_by_id(old.id)
    assert row["title"] == "Restored" and not row["is_done"] and row["due_date"] == old.due_date
    view.nav_manager.navigate_to.assert_not_called()
    native.reset_mock()
    await svc.reschedule_digests()
    methods = [call.kwargs["method_name"] for call in native.call_args_list]
    assert methods.count("cancel_all") == 1
    assert "cancel" not in methods
    assert await db.get_setting("custom_reminder_alarm_ids") == []
    assert await db.get_setting("inactivity_alarm_ids") == []
    native.reset_mock()
    await svc.reschedule_digests()
    assert all(call.kwargs["method_name"] != "cancel_all" for call in native.call_args_list)
    services.state.notifications_enabled = True
    await svc._schedule_custom_reminders()
    await tap(json.loads(native.call_args.kwargs["arguments"]["payload"]), "task_done")
    assert (await db.load_task_by_id(old.id))["is_done"]


@pytest.mark.parametrize("fail", [False, True])
async def test_tap_waiting_for_restore_uses_committed_generation(services, monkeypatch, fail):
    monkeypatch.setattr(NotificationService, "_instance", None)
    task = await TrebnicAPI(services).add_task("Original")
    generation = db.data_generation
    svc = NotificationService()
    payload = json.loads(svc._encode_payload(task.id, svc._task_nudge_payload(task, date.today())))
    inside, release = asyncio.Event(), asyncio.Event()
    reconcile = db._reconcile_spent_seconds

    async def pause(conn):
        inside.set()
        await release.wait()
        if fail:
            raise DatabaseError("interrupted")
        await reconcile(conn)

    monkeypatch.setattr(db, "_reconcile_spent_seconds", pause)
    restore = asyncio.create_task(db.import_all([], [{"title": "Replacement", "id": task.id}], [], [], {}))
    await asyncio.wait_for(inside.wait(), 2)
    action = asyncio.create_task(svc.handle_task_notification_action("task_done", task.id, generation, payload))
    try:
        await asyncio.sleep(0)
        assert not action.done()
    finally:
        release.set()
    if fail:
        with pytest.raises(DatabaseError):
            await restore
    else:
        await restore
    assert await action == ("done" if fail else "noop")
    row = await db.load_task_by_id(task.id)
    assert row["title"] == ("Original" if fail else "Replacement")
    assert bool(row["is_done"]) == fail


@pytest.mark.parametrize("action,key", [("reading_later", "reading_suggestion_at"),
                                         ("reading_stop", "reading_suggestions_enabled")])
async def test_reading_notification_applies_and_reschedules(services, monkeypatch, action, key):
    import app

    monkeypatch.setattr(NotificationService, "_instance", None)
    svc = NotificationService()
    monkeypatch.setattr(app, "notification_service", svc)
    queued, workers = [], []
    svc._schedule_async = workers.append
    svc._running = True
    svc._schedule_all_digests = AsyncMock()
    view = SimpleNamespace(page=SimpleNamespace(run_task=queued.append), state=services.state)
    await TrebnicApp._on_notification_tapped(view, {"action_id": action, "task_id": 1,
        "payload": {"kind": "reading", "data_generation": db.data_generation}})
    assert not queued
    await asyncio.wait_for(workers.pop()(), 2)
    svc._schedule_all_digests.assert_awaited_once()
    assert await db.get_setting(key) is not None


async def test_windows_polls_and_delivers_a_due_reminder(services, monkeypatch):
    monkeypatch.setattr(NotificationService, "_instance", None)
    svc = NotificationService()
    scheduled = []
    svc.inject_dependencies(SimpleNamespace(platform=PagePlatform.WINDOWS), scheduled.append, lambda: services.state)
    assert svc.backend == NotificationBackend.PLYER and svc._flet_notifications is None
    state = services.state
    state.notifications_enabled = state.daily_digest_enabled = True
    state.daily_digest_time = time(0)
    state.quiet_hours_start = state.quiet_hours_end = None
    await TrebnicAPI(services).add_task("Desktop reminder", due_date=date.today())
    sent = Mock()
    monkeypatch.setattr("services.notification_desktop.plyer_notification", SimpleNamespace(notify=sent))
    monkeypatch.setattr("services.notification_desktop.SCHEDULER_INTERVAL_SECONDS", 0)
    check = svc._check_and_fire_digests

    async def poll_once():
        await check()
        svc.stop_scheduler()

    monkeypatch.setattr(svc, "_check_and_fire_digests", poll_once)
    try:
        svc.start_scheduler()
        assert svc._scheduler_loop in scheduled
        await asyncio.wait_for(svc._scheduler_loop(), 2)
        digest = t("tasks_due_today").format(count=1)
        assert any(call.kwargs["message"] == digest for call in sent.call_args_list)
        assert await db.get_setting("last_daily_digest_date") == date.today().isoformat()
    finally:
        svc.stop_scheduler()


async def test_delivery_waits_for_sqlite_and_retries_locked_tap(services, monkeypatch):
    import app

    monkeypatch.setattr(NotificationService, "_instance", None)
    svc = NotificationService()
    monkeypatch.setattr(app, "notification_service", svc)
    monkeypatch.setattr(svc, "request_reschedule", Mock())
    task = await TrebnicAPI(services).add_task("commit test", due_date=date.today())
    view = SimpleNamespace(page=Mock(), snack=Mock(), nav_manager=Mock())
    event_bus.subscribe(AppEvent.NOTIFICATION_TAPPED, lambda data: TrebnicApp._on_notification_tapped(view, data))
    client = FletAndroidNotifications(on_notification_tap=svc._on_notification_tapped)
    page = Mock()
    page.session.after_event = AsyncMock()
    monkeypatch.setattr(FletAndroidNotifications, "page", property(lambda _: page))
    message = json.dumps({"event_id": "id", "action_id": "task_done",
                          "payload": svc._encode_payload(task.id, svc._task_nudge_payload(task, date.today()))})
    order = []
    client.ack_notification = AsyncMock(side_effect=lambda _: order.append("ack"))
    monkeypatch.setattr(svc, "_is_app_locked", lambda: True)
    await client._trigger_event("notification_tap", message)
    assert not order
    monkeypatch.setattr(svc, "_is_app_locked", lambda: False)
    commit = db._conn.commit
    paused, release = asyncio.Event(), asyncio.Event()

    async def hold():
        paused.set()
        await release.wait()
        await commit()
        order.append("commit")

    monkeypatch.setattr(db._conn, "commit", hold)
    pending = asyncio.create_task(client._trigger_event("notification_tap", message))
    try:
        await asyncio.wait_for(paused.wait(), 3)
        assert not order
    finally:
        release.set()
        await pending
    assert order[0] == "commit" and order[-1] == "ack"
    assert (await db.load_task_by_id(task.id))["is_done"]
    await client._trigger_event("notification_tap", message)
    assert client.ack_notification.await_count == 2
    view.page.run_task.assert_not_called()


async def test_locked_worker_requires_retry(monkeypatch):
    from flet_android_background import RetryWork
    from services import notification_actions as actions

    monkeypatch.setattr(asyncio, "open_unix_connection", AsyncMock(side_effect=FileNotFoundError), raising=False)
    monkeypatch.setattr(actions, "apply_action", AsyncMock(return_value="locked"))
    monkeypatch.setattr(actions.db, "close", AsyncMock())
    with pytest.raises(RetryWork):
        await actions.handle(SimpleNamespace(payload={}))


async def test_notification_timer_ack_waits_and_replay_after_stop_is_inert(services, monkeypatch):
    from ui.timer_controller import TimerController

    task = await TrebnicAPI(services).add_task("Timer", due_date=date.today())
    timer = services.timer
    timer.inject_dependencies(services.time_entry, services.task, lambda fn: asyncio.create_task(fn()))
    controller = TimerController(Mock(), timer, Mock(), Mock())
    view = SimpleNamespace(service=services.task, nav_manager=Mock(), state=services.state, timer_ctrl=controller)
    svc = notifications.notification_service
    monkeypatch.setattr(svc, "_is_app_locked", lambda: False)
    event_bus.subscribe(AppEvent.NOTIFICATION_TAPPED, lambda data: TrebnicApp._on_notification_tapped(view, data))
    client = FletAndroidNotifications(on_notification_tap=svc._on_notification_tapped)
    page = Mock()
    page.session.after_event = AsyncMock()
    monkeypatch.setattr(FletAndroidNotifications, "page", property(lambda _: page))
    message = json.dumps({"event_id": "start", "action_id": "task_start",
                          "payload": svc._encode_payload(task.id, svc._task_nudge_payload(task, date.today()))})
    client.ack_notification = AsyncMock()
    commit = db._conn.commit
    paused, release = asyncio.Event(), asyncio.Event()

    async def hold():
        paused.set()
        await release.wait()
        await commit()

    monkeypatch.setattr(db._conn, "commit", hold)
    delivery = asyncio.create_task(client._trigger_event("notification_tap", message))
    try:
        await asyncio.wait_for(paused.wait(), 3)
        client.ack_notification.assert_not_awaited()
    finally:
        release.set()
        await delivery
    client.ack_notification.assert_awaited_once()
    assert timer.running and timer.current_entry.id
    await timer.finish_matching(lambda _: True)
    await client._trigger_event("notification_tap", message)
    assert not timer.running
    assert client.ack_notification.await_count == 2
    assert not await services.time_entry.load_orphaned_running()
    controller.cleanup()


async def test_notification_timer_rollback_releases_token(services, monkeypatch):
    task = await TrebnicAPI(services).add_task("Retry")
    timer = services.timer
    timer.inject_dependencies(services.time_entry, services.task, lambda fn: asyncio.create_task(fn()))
    with monkeypatch.context() as patch:
        patch.setattr(db._conn, "commit", AsyncMock(side_effect=DatabaseError("write failed")))
        with pytest.raises(DatabaseError):
            await timer.start_from_notification(task, "once")
    assert not timer.running and not await services.time_entry.load_orphaned_running()
    assert await timer.start_from_notification(task, "once")
    await timer.finish_matching(lambda _: True)
    assert not await timer.start_from_notification(task, "once")


@pytest.mark.parametrize("action,key,new_value", [
    ("reading_later", "reading_suggestion_at", "2030-01-01T10:00:00"),
    ("reading_stop", "reading_suggestions_enabled", True),
])
async def test_duplicate_reading_action_preserves_later_choice(services, monkeypatch, action, key, new_value):
    svc = notifications.notification_service
    monkeypatch.setattr(svc, "request_reschedule", Mock())
    view = SimpleNamespace(state=services.state)
    payload = json.loads(svc._encode_payload(1, {"kind": "reading"}))
    assert payload["action_token"]
    tap = {"task_id": 1, "action_id": action, "payload": payload}
    await TrebnicApp._on_notification_tapped(view, tap)
    await db.set_setting(key, new_value)
    services.state.reading_suggestions_enabled = True
    await TrebnicApp._on_notification_tapped(view, tap)
    assert await db.get_setting(key) == new_value and services.state.reading_suggestions_enabled
    svc.request_reschedule.assert_called_once()
