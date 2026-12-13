from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest

from database import db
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
        await alarms._plan_alarm(9000)
        await alarms._plan_alarm(9001)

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
