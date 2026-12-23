from datetime import datetime, time, timedelta
from unittest.mock import AsyncMock, Mock, patch

import pytest

from database import DatabaseError, db
from events import AppEvent, event_bus
from models.entities import Task
from services.notification_service import NotificationBackend, NotificationError, NotificationService


@pytest.fixture
def alarms(services):
    NotificationService.reset_instance()
    svc = NotificationService()
    svc._backend = NotificationBackend.FLET_EXTENSION
    svc._flet_notifications = AsyncMock()
    svc._flet_notifications.get_pending_notifications.return_value = []
    svc._flet_notifications.get_active_notifications.return_value = []
    svc._get_state = lambda: services.state
    services.state.notifications_enabled = True
    svc._prepare_task_actions = AsyncMock()
    svc._running = True
    yield svc
    NotificationService.reset_instance()


async def test_encrypted_plan_removes_old_details_before_failed_replacement(alarms):
    native = alarms._flet_notifications
    native.get_pending_notifications.return_value = [{"id": 9000}, {"id": 123456}]
    native.schedule_notification.return_value = "failed"
    await db.set_setting("encryption_enabled", True)

    async def plan(state):
        await alarms._plan_alarm(9000, "private title", "private text", datetime.now() + timedelta(hours=1), 5)

    alarms._schedule_android_digests = plan
    assert not await alarms._schedule_all_digests()
    native.cancel.assert_awaited_once_with(9000)
    call = native.schedule_notification.await_args.kwargs
    assert "private title" not in str(call) and "private text" not in str(call)
    assert '"private": true' in call["payload"] and not call.get("actions")


async def test_lock_clears_displayed_details_even_when_reusing_id(alarms):
    native = alarms._flet_notifications
    native.get_active_notifications.return_value = [
        {"id": 9000, "title": "Private"}, {"id": 23, "channel_id": "trebnic_reminders"}, {"id": 7301},
    ]
    native.get_pending_notifications.return_value = [{"id": 9000, "payload": '{"private":true}'}]
    native.schedule_notification.return_value = "ok"
    alarms.set_lock_state_provider(lambda: True)

    async def plan(state):
        await alarms._plan_alarm(9000, "Private", "Text", datetime.now() + timedelta(hours=1), 5)

    alarms._schedule_android_digests = plan
    assert await alarms._schedule_all_digests()
    assert [call.args[0] for call in native.cancel.await_args_list] == [23, 9000]
    assert "Private" not in str(native.schedule_notification.await_args)


async def test_near_overflow_replaces_last_slot_with_summary(alarms, monkeypatch):
    monkeypatch.setattr("services.notification_android._ALARM_BUDGET", 2)
    when = datetime.now() + timedelta(hours=1)

    async def plan(state):
        for nid in range(3):
            await alarms._plan_alarm(nid + 1, "title", "body", when, None)

    alarms._schedule_android_digests = plan
    alarms._schedule_extension_notification = AsyncMock(return_value=True)
    assert await alarms._schedule_all_digests()
    calls = alarms._schedule_extension_notification.await_args_list
    assert len(calls) == 2 and calls[-1].kwargs["payload"] == {"kind": "overflow", "count": 2}


async def test_failure_retains_previous_alarms(alarms):
    native = alarms._flet_notifications
    native.get_pending_notifications.return_value = [{"id": i} for i in range(9000, 16000, 1000)]
    native.schedule_notification.side_effect = NotificationError("failed")
    alarms._last_reschedule_at = datetime.now()

    async def schedule(state):
        for day in range(7):
            await alarms._plan_alarm(
                9000 + day * 1000, "title", "body", datetime.now() + timedelta(days=day+1), None)

    alarms._schedule_android_digests = schedule
    assert not await alarms._run_reschedule_now()
    assert native.schedule_notification.await_count == 7
    native.cancel.assert_not_awaited()
    assert alarms._last_reschedule_at is None
    assert alarms.request_reschedule_if_stale()
    native.get_active_notifications.return_value = [{"id": 9004}]
    native.schedule_notification.side_effect = None
    native.schedule_notification.return_value = "ok"
    assert await alarms._run_reschedule_now()
    assert all(c.args[0] not in range(9000, 16000, 1000) for c in native.cancel.await_args_list)
    native.cancel.assert_awaited_once_with(9004)


@pytest.mark.parametrize("key", ["custom_reminder_alarm_ids", "inactivity_alarm_ids"])
async def test_failed_cancel_retains_id(alarms, key):
    await db.set_setting(key, [87, 88])
    alarms._flet_notifications.cancel.side_effect = [NotificationError("failed"), "ok", "ok"]
    native = alarms._flet_notifications
    native.get_pending_notifications.return_value = [{"id": 87}, {"id": 88}]
    alarms._get_state().notifications_enabled = False
    assert not await alarms._schedule_all_digests()
    assert await db.get_setting(key) == [87]
    assert await alarms._schedule_all_digests()
    assert await db.get_setting(key) == []


@pytest.mark.parametrize("failure", [False, TimeoutError(), ConnectionError()])
async def test_sparse_inventory_and_partial_failure(alarms, failure):
    native = alarms._flet_notifications
    native.get_pending_notifications.return_value = [{"id": i} for i in (9000, 9001, 9003, 10099, 123, 26002)]
    native.get_active_notifications.return_value = [{"id": i} for i in (9001, 9005, 26002, 20003, 27000)]
    await db.set_setting("custom_reminder_alarm_ids", [123, 124])
    alarms._schedule_extension_notification = AsyncMock(side_effect=[failure, True])

    async def plan(state):
        when = datetime.now() + timedelta(days=1)
        await alarms._plan_alarm(9000, scheduled_time=when)
        await alarms._plan_alarm(9001, scheduled_time=when)

    alarms._schedule_android_digests = plan
    assert not await alarms._schedule_all_digests()
    assert [c.args[0] for c in native.cancel.await_args_list] == [123, 9005, 10099, 26002]
    assert await db.get_setting("custom_reminder_alarm_ids") == []
    native.get_pending_notifications.assert_awaited_once()
    native.get_active_notifications.assert_awaited_once()


@pytest.mark.parametrize("method", ["get_active_notifications", "get_pending_notifications"])
async def test_inventory_failure_keeps_records(alarms, method):
    await db.set_setting("inactivity_alarm_ids", [789])
    alarms._get_state().notifications_enabled = False
    getattr(alarms._flet_notifications, method).side_effect = NotificationError("failed")
    assert not await alarms._schedule_all_digests()
    alarms._flet_notifications.cancel.assert_not_awaited()
    assert await db.get_setting("inactivity_alarm_ids") == [789]


@pytest.mark.parametrize("invalid", [None, {}, [{}], [{"id": True}], [{"id": "9000"}], [None]])
async def test_malformed_inventory_does_not_prune(alarms, invalid):
    native = alarms._flet_notifications
    native.get_pending_notifications.return_value = [{"id": 9000}]
    native.get_active_notifications.return_value = invalid
    alarms._get_state().notifications_enabled = False
    assert not await alarms._schedule_all_digests()
    native.cancel.assert_not_awaited()


async def test_empty_inventory_skips_cancel(alarms):
    alarms._get_state().notifications_enabled = False
    assert await alarms._schedule_all_digests()
    alarms._flet_notifications.cancel.assert_not_awaited()


async def test_calendar_lifecycle(alarms, monkeypatch):
    monkeypatch.setenv("FLET_PLATFORM", "android")
    with patch("flet_android_background.ForegroundService") as worker:
        worker.return_value = AsyncMock()
        await alarms._sync_renewal()
        await alarms._sync_renewal()
        worker.return_value.schedule_calendar.assert_awaited_once()
        alarms._get_state().notifications_enabled = False
        await alarms._sync_renewal()
        worker.return_value.cancel_calendar.assert_awaited_once_with("trebnic-reminders")


async def test_worker_retries_are_bounded(alarms, monkeypatch):
    alarms._reschedule_dirty = True
    sleep = AsyncMock()
    monkeypatch.setattr("services.notification_service.asyncio.sleep", sleep)
    alarms._run_reschedule_now = AsyncMock(return_value=False)
    await alarms._reschedule_worker(0, "test")
    assert alarms._run_reschedule_now.await_count == 4
    assert [call.args[0] for call in sleep.await_args_list] == [5, 10, 20]
    assert not alarms._reschedule_worker_active


async def test_daily_job_renews_when_app_closed(monkeypatch):
    from services import notification_actions as actions
    connect = AsyncMock(side_effect=FileNotFoundError())
    rebuild = AsyncMock()
    monkeypatch.setattr(actions.asyncio, "open_unix_connection", connect, raising=False)
    monkeypatch.setattr(actions, "_rebuild_alarms", rebuild)
    monkeypatch.setattr(actions.db, "close", AsyncMock())
    await actions.renew(None)
    rebuild.assert_awaited_once_with({"renew": True})


@pytest.mark.parametrize(("setting", "protected"), [
    ("daily_digest_enabled", [9000]),
    ("evening_preview_enabled", [9001]),
    ("overdue_nudge_enabled", [9002]),
    ("task_nudges_enabled", [20000, 20001, 20002, 20099]),
])
async def test_failed_read_preserves_only_affected_slots(alarms, monkeypatch, setting, protected):
    state = alarms._get_state()
    state.daily_digest_enabled = state.evening_preview_enabled = False
    state.overdue_nudge_enabled = state.task_nudges_enabled = False
    setattr(state, setting, True)
    native = alarms._flet_notifications
    native.get_pending_notifications.return_value = [{"id": nid} for nid in [*protected, 10099]]
    native.schedule_notification.return_value = "ok"
    original = db.load_tasks_filtered
    attempts = 0

    async def fail_once(**kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise DatabaseError("busy")
        return await original(**kwargs)

    monkeypatch.setattr(db, "load_tasks_filtered", fail_once)
    assert not await alarms._run_reschedule_now()
    assert alarms._last_reschedule_at is None
    assert alarms._failed_ids == set(protected)
    native.cancel.assert_awaited_once_with(10099)
    assert await alarms._run_reschedule_now()
    assert alarms._last_reschedule_at is not None
    assert not alarms._failed_ids


async def test_incomplete_custom_plan_defers_cleanup(alarms):
    alarms._custom_reminder_tasks = AsyncMock(side_effect=DatabaseError("busy"))
    alarms._flet_notifications.get_pending_notifications.return_value = [{"id": 2001234}]
    await db.set_setting("custom_reminder_alarm_ids", [2001234])
    assert not await alarms._run_reschedule_now()
    alarms._flet_notifications.cancel.assert_not_awaited()
    assert await db.get_setting("custom_reminder_alarm_ids") == [2001234]


@pytest.mark.parametrize("failure", [NotificationError("cancel"), TimeoutError()])
async def test_disable_retries_failed_cancellation_immediately(alarms, failure, monkeypatch):
    alarms._get_state().notifications_enabled = False
    native = alarms._flet_notifications
    native.get_pending_notifications.return_value = [{"id": 9000}]
    native.cancel.side_effect = [failure, "ok"]
    jobs = []
    alarms._schedule_async = jobs.append
    sleep = AsyncMock()
    monkeypatch.setattr("services.notification_service.asyncio.sleep", sleep)
    assert not await alarms.reschedule_digests()
    retry, = jobs
    await retry()
    assert native.cancel.await_count == 2
    sleep.assert_not_awaited()
    assert alarms._last_reschedule_at is not None
    assert not alarms._failed_ids


@pytest.mark.parametrize("during", ["last_attempt", "last_delay"])
async def test_edit_gets_fresh_retry_budget(alarms, monkeypatch, during):
    queued = []
    alarms._schedule_async = queued.append
    delays = []
    calls = 0

    async def sleep(seconds):
        delays.append(seconds)
        if during == "last_delay" and seconds == 20:
            alarms.request_reschedule("edit")

    async def run():
        nonlocal calls
        calls += 1
        if during == "last_attempt" and calls == 4:
            alarms.request_reschedule("edit")
        return calls == 6

    monkeypatch.setattr("services.notification_service.asyncio.sleep", sleep)
    alarms._run_reschedule_now = run
    alarms.request_reschedule("first", urgent=True)
    job, = queued
    await job()
    assert calls == 6
    assert delays == ([5, 10, 20, 2, 5] if during == "last_attempt" else [5, 10, 20, 5, 10])
    assert not alarms._reschedule_dirty and not alarms._reschedule_worker_active
    assert len(queued) == 1


async def test_custom_ids_never_overlap_inactivity(alarms, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls):
            return cls(2026, 12, 15, 7)

    monkeypatch.setattr("services.notification_service.datetime", Clock)
    monkeypatch.setattr("services.notification_android.datetime", Clock)
    monkeypatch.setattr("services.notification_desktop.datetime", Clock)
    today = Clock.now().date()
    state = alarms._get_state()
    state.daily_digest_time = time(8)
    tasks = [
        Task(title=str(i), id=i, due_date=today, reminder_time="12:30",
             project_id=None, estimated_seconds=600, spent_seconds=0)
        for i in [15624, 15625, 15625 + 2**25, 2**63 - 1]
    ]
    alarms._custom_reminder_tasks = AsyncMock(return_value=tasks)
    alarms._inactivity_tasks = AsyncMock(side_effect=lambda day: tasks[:1] if day == today else [])
    alarms._schedule_extension_notification = AsyncMock(return_value=True)
    await alarms._schedule_custom_reminders(state)
    await alarms._schedule_inactivity_reminders(state)
    ids = await db.get_setting("custom_reminder_alarm_ids")
    assert len(set(ids)) == 4 and all(i < 0 for i in ids)
    assert all(-(2**31) <= nid < 3000000 for nid in ids)
    assert await db.get_setting("inactivity_alarm_ids") == [3000000]
    await alarms._schedule_custom_reminders(state)
    assert await db.get_setting("custom_reminder_alarm_ids") == ids


@pytest.mark.parametrize("delivered", [False, True])
async def test_fired_event_requires_success(alarms, delivered, monkeypatch):
    monkeypatch.setattr(alarms, "_is_in_quiet_hours", lambda: False)
    alarms._deliver_immediate = AsyncMock(return_value=delivered)
    with patch.object(event_bus, "emit") as emit:
        await alarms.show_immediate("Title", "Body", task_id=5)
        if delivered:
            emit.assert_called_once_with(AppEvent.NOTIFICATION_FIRED,
                                         {"task_id": 5, "ntype": "immediate", "payload": None})
        else:
            emit.assert_not_called()


async def test_reuse_requires_unchanged_plan_and_pending_payload(alarms):
    native = alarms._flet_notifications
    native.schedule_notification.return_value = "ok"
    when = datetime.now() + timedelta(days=1)

    async def schedule(state):
        await alarms._plan_alarm(9000, "Title", "Body", when, None)

    alarms._schedule_android_digests = schedule
    assert await alarms._schedule_all_digests()
    pending = {"id": 9000, "payload": native.schedule_notification.call_args.kwargs["payload"]}
    native.get_pending_notifications.return_value = [pending]
    assert await alarms._schedule_all_digests()
    assert native.schedule_notification.await_count == 1
    when += timedelta(minutes=5)
    assert await alarms._schedule_all_digests()
    assert native.schedule_notification.await_count == 2
    assert await alarms._schedule_all_digests()
    assert native.schedule_notification.await_count == 3
    native.get_pending_notifications.return_value = []
    native.get_active_notifications.return_value = [{"id": 9000}]
    assert await alarms._schedule_all_digests()
    assert native.schedule_notification.await_count == 4


async def test_custom_alarm_access_change_upgrades_and_downgrades(alarms):
    native = alarms._flet_notifications
    alarms._page = Mock()
    alarms.request_reschedule = Mock()
    state = alarms._get_state()
    state.quiet_hours_enabled = False
    task = Task("Personal", 0, 60, None, datetime.now().date() + timedelta(days=1),
                id=1, reminder_time="15:00")
    alarms._custom_reminder_tasks = AsyncMock(return_value=[task])
    alarms._schedule_extension_notification = AsyncMock(return_value=True)
    native.can_schedule_exact_notifications.return_value = False
    await alarms._schedule_custom_reminders(state)
    assert alarms._schedule_extension_notification.call_args.kwargs["schedule_mode"] == "inexact_allow_while_idle"
    native.request_exact_alarm_permission.assert_not_awaited()
    native.can_schedule_exact_notifications.side_effect = [False, True, True, True, False]
    await alarms.request_exact_alarm_permission()
    native.request_exact_alarm_permission.assert_awaited_once()
    await alarms._schedule_custom_reminders(state)
    assert alarms._schedule_extension_notification.call_args.kwargs["schedule_mode"] == "exact_allow_while_idle"
    await alarms.check_exact_access(reschedule=True)
    alarms.request_reschedule.assert_called_once_with("alarm_access", urgent=True)
    await alarms.check_exact_access(reschedule=True)
    assert alarms.request_reschedule.call_count == 2 and alarms.exact_access is False


async def test_alarm_budget_prioritizes_nearest_across_sources(alarms, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls):
            return cls(2030, 1, 1, 10)

    monkeypatch.setattr("services.notification_service.datetime", Clock)
    monkeypatch.setattr("services.notification_android.datetime", Clock)
    monkeypatch.setattr("services.notification_desktop.datetime", Clock)
    tasks = [Task(str(i), 0, 0, None, None, id=i+1, reminder_time=f"12:{i:02}",
                  reminder_weekdays=list(range(7))) for i in range(15)]
    alarms._custom_reminder_tasks = AsyncMock(return_value=tasks)
    alarms.check_exact_access = AsyncMock(return_value=True)
    scheduled = []

    async def schedule(notification_id, title, body, scheduled_time, task_id, **kwargs):
        scheduled.append(scheduled_time)
        return True

    async def plan(state):
        await alarms._schedule_custom_reminders(state)
        await alarms._plan_alarm(9000, "title", "body", Clock(2030, 1, 1, 11), None)

    alarms._schedule_extension_notification = schedule
    alarms._schedule_android_digests = plan
    assert await alarms._schedule_all_digests()
    assert alarms._deferred_alarms == 121
    assert len(scheduled) == 420 and scheduled == sorted(scheduled)
    assert scheduled[0].hour == 11 and scheduled[15] == Clock(2030, 1, 1, 12, 14)
    assert len(await db.get_setting("custom_reminder_alarm_ids")) == 419
