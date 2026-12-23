"""Notification helpers and extension integration tests."""
import asyncio
import json
from datetime import date, datetime, time, timedelta
from unittest.mock import AsyncMock, Mock
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from flet import PagePlatform

from i18n import t
from api import TrebnicAPI
from config import DIGEST_NOTIFICATION_ID, PREVIEW_NOTIFICATION_ID
from models.entities import AppState, Task
from services.notification_service import (
    FletAndroidNotifications, NotificationBackend, NotificationService, OverdueDigestResult, db,
)


@pytest.fixture
def svc() -> NotificationService:
    NotificationService.reset_instance()
    return NotificationService()


def _make_task(due: date, title: str = "Buy milk", task_id: int = 42) -> Task:
    return Task(
        title=title,
        spent_seconds=0,
        estimated_seconds=900,
        project_id=None,
        due_date=due,
        id=task_id,
    )


async def test_actions_without_app_storage_stay_in_foreground(svc, monkeypatch):
    monkeypatch.delenv("FLET_APP_STORAGE_DATA", raising=False)
    listen = AsyncMock()
    monkeypatch.setattr("services.notification_actions.listen", listen)
    svc._backend = NotificationBackend.FLET_EXTENSION
    svc._flet_notifications = AsyncMock()
    svc._headless_actions = True
    await svc._prepare_task_actions()
    listen.assert_not_awaited()
    assert not svc._headless_actions
    assert all(action["shows_user_interface"] for action in svc._task_nudge_actions())


async def test_unlock_tolerates_unavailable_notification_bridge(svc):
    replay = AsyncMock(side_effect=[TimeoutError(), RuntimeError(), None])
    svc._flet_notifications = SimpleNamespace(replay_notifications=replay)
    for _ in range(3):
        await svc.replay_pending_actions()
    assert replay.await_count == 3


def test_task_nudge_payload_shape(svc: NotificationService) -> None:
    target = date(2026, 5, 2)
    task = _make_task(due=target, task_id=7)
    payload = svc._task_nudge_payload(task, target)
    assert payload == {"kind": "task_nudge", "task_id": 7, "target_date": "2026-05-02", "due_date": target.isoformat()}


def test_task_nudge_actions_shape(svc: NotificationService) -> None:
    actions = svc._task_nudge_actions()
    ids = [a["id"] for a in actions]
    assert ids == ["task_done", "task_postpone_1d", "task_start"]
    assert all(action["shows_user_interface"] for action in actions)
    assert actions[2]["title"] == t("notif_action_start")
    for a in actions:
        assert a["cancel_notification"] is True
        assert a["title"]


def test_task_nudge_text_due_today(svc: NotificationService) -> None:
    target = date(2026, 5, 2)
    task = _make_task(due=target, title="Submit report")
    title, body = svc._task_nudge_text(task, target)
    assert title == "Submit report"
    assert body == t("task_nudge_due_today_body")


def test_task_nudge_text_overdue(svc: NotificationService) -> None:
    target = date(2026, 5, 2)
    overdue = date(2026, 4, 28)
    task = _make_task(due=overdue, title="File taxes")
    title, body = svc._task_nudge_text(task, target)
    assert title == "File taxes"
    assert overdue.strftime("%b %d") in body


def test_task_nudge_summary_count(svc: NotificationService) -> None:
    target = date(2026, 5, 2)
    candidates = [_make_task(due=target, title=f"t{i}", task_id=i) for i in range(5)]
    title, body, _style = svc._task_nudge_summary(candidates)
    assert "5" in title
    assert body == t("task_nudges_summary_body")


def test_locked_task_nudge_text_hides_details(svc: NotificationService, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc, "_is_app_locked", lambda: True)
    target = date(2026, 5, 2)
    task = _make_task(due=target, title="Private task")
    title, body = svc._task_nudge_text(task, target)
    assert title == t("task_reminder")
    assert body == t("unlock_to_see_details")


def test_locked_task_nudge_summary_uses_count(svc: NotificationService, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc, "_is_app_locked", lambda: True)
    target = date(2026, 5, 2)
    candidates = [_make_task(due=target, title=f"t{i}", task_id=i) for i in range(3)]
    title, body, style = svc._task_nudge_summary(candidates)
    assert title == t("task_nudge_count_many").replace("{count}", "3")
    assert body == t("unlock_to_see_details")
    assert style is None


@pytest.mark.parametrize("hour, offset, day_delta", [(12, 1, 0), (12, -1, 1), (23, 1, 1), (0, -1, 0)])
def test_next_trigger_time(svc: NotificationService, monkeypatch, hour, offset, day_delta) -> None:
    now = datetime(2026, 11, 1, hour, 30)
    class FixedDateTime(datetime):
        @classmethod
        def now(cls):
            return now
    monkeypatch.setattr("services.notification_service.datetime", FixedDateTime)
    monkeypatch.setattr("services.notification_android.datetime", FixedDateTime)
    monkeypatch.setattr("services.notification_desktop.datetime", FixedDateTime)
    target = (now + timedelta(hours=offset)).time()
    trigger = svc._next_trigger_time(target)
    assert trigger == datetime.combine(now.date() + timedelta(days=day_delta), target)


@pytest.mark.parametrize("enabled,trigger,expected", [
    (True, "2026-10-24T21:59", "2026-10-24T21:59"),
    (True, "2026-10-24T22:00", "2026-10-25T07:00"),
    (True, "2026-10-25T06:59", "2026-10-25T07:00"),
    (True, "2026-10-25T07:00", "2026-10-25T07:00"),
    (False, "2026-10-24T22:00", "2026-10-24T22:00"),
])
def test_sleep_hours_use_local_bedtime_and_wake_time(enabled, trigger, expected):
    zone = ZoneInfo("Europe/Bucharest")
    state = AppState(quiet_hours_enabled=enabled)
    original = datetime.fromisoformat(trigger).replace(tzinfo=zone)
    delivery = NotificationService._allowed_time(original, state)
    assert delivery.timestamp() == datetime.fromisoformat(expected).replace(tzinfo=zone).timestamp()


async def test_rebuild_while_asleep_preserves_deferred_alarms(services, svc, bridge, monkeypatch):
    now = datetime.combine(date.today(), time(4))

    class Clock(datetime):
        @classmethod
        def now(cls):
            return now

    monkeypatch.setattr("services.notification_service.datetime", Clock)
    monkeypatch.setattr("services.notification_android.datetime", Clock)
    monkeypatch.setattr("services.notification_desktop.datetime", Clock)
    state = services.state
    svc._get_state = lambda: state
    state.notifications_enabled = state.evening_preview_enabled = True
    state.quiet_hours_start, state.quiet_hours_end = time(15), time(8, 45)
    state.daily_digest_time, state.task_nudge_time = time(5, 45), time(7)
    state.evening_preview_time, state.overdue_nudge_time = time(22), time(4)
    api = TrebnicAPI(services)
    yesterday = now.date() - timedelta(days=1)
    task = await api.add_task("Late reminder", due_date=yesterday)
    task.reminder_time = "23:00"
    await services.task.persist_task(task)
    await api.add_task("Tomorrow", due_date=now.date() + timedelta(days=1))
    await api.add_task("Nudge", due_date=now.date())
    monkeypatch.setattr(db, "get_reading_suggestion", AsyncMock(return_value=(task.id, "Book", now)))
    bridge.side_effect = lambda method_name, **kwargs: {
        "can_schedule_exact_notifications": "true", "get_pending_notifications": "[]",
        "get_active_notifications": "[]",
    }.get(method_name, "ok")
    await svc.reschedule_digests()
    alarms = [c.kwargs["arguments"] for c in bridge.call_args_list if c.kwargs["method_name"] == "schedule_notification"]
    wake = datetime.combine(now.date(), state.quiet_hours_end)
    assert all(datetime.fromtimestamp(a["scheduled_epoch_ms"] / 1000).time() == wake.time() for a in alarms)
    kinds = {json.loads(a["payload"]).get("kind") for a in alarms}
    assert {"inactivity", "task_nudge", "reading", "unassigned_review"} <= kinds
    due = [a for a in alarms if a["scheduled_epoch_ms"] == int(wake.timestamp() * 1000)]
    assert {DIGEST_NOTIFICATION_ID, PREVIEW_NOTIFICATION_ID} <= {a["id"] for a in due}
    preview = next(a for a in due if a["id"] == PREVIEW_NOTIFICATION_ID)
    assert preview["body"] == t("tasks_due_today").format(count=1)
    assert sum(a["title"] == task.title and a["schedule_mode"] == "exact_allow_while_idle" for a in due) == 1
    assert any(json.loads(a["payload"]).get("target_date") == yesterday.isoformat() for a in due)

    deliver = AsyncMock()
    monkeypatch.setattr(svc, "_deliver_immediate", deliver)
    await svc._check_and_fire_digests()
    deliver.assert_not_awaited()
    now = wake
    await svc._check_and_fire_digests()
    assert any(c.args and c.args[0] == task.title for c in deliver.call_args_list)
    count = deliver.await_count
    await svc._check_and_fire_digests()
    assert deliver.await_count == count


@pytest.mark.asyncio
async def test_notification_reschedule_requests_are_coalesced(
    svc: NotificationService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    async def fake_schedule_all() -> None:
        nonlocal calls
        calls += 1

    def schedule_async(fn):
        return asyncio.create_task(fn())

    monkeypatch.setattr(svc, "_schedule_all_digests", fake_schedule_all)
    svc._schedule_async = schedule_async
    svc._running = True
    svc._reschedule_debounce_seconds = 0.01

    for _ in range(5):
        svc.request_reschedule("test")

    await asyncio.sleep(0.05)
    assert calls == 1


@pytest.mark.asyncio
async def test_notification_reschedule_reruns_when_dirty_during_rebuild(
    svc: NotificationService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    async def fake_schedule_all() -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            svc.request_reschedule("during_rebuild")

    def schedule_async(fn):
        return asyncio.create_task(fn())

    monkeypatch.setattr(svc, "_schedule_all_digests", fake_schedule_all)
    svc._schedule_async = schedule_async
    svc._running = True
    svc._reschedule_debounce_seconds = 0.01

    svc.request_reschedule("first", urgent=True)

    await asyncio.sleep(0.05)
    assert calls == 2


def test_notification_resume_reschedule_only_when_stale(
    svc: NotificationService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    queued = 0

    def fake_request(reason: str = "change", *, urgent: bool = False) -> None:
        nonlocal queued
        queued += 1

    monkeypatch.setattr(svc, "request_reschedule", fake_request)
    svc._running = True
    svc._last_reschedule_at = datetime.now()

    assert svc.request_reschedule_if_stale("resume") is False
    assert queued == 0

    svc._last_reschedule_at = datetime.now() - timedelta(minutes=20)
    assert svc.request_reschedule_if_stale("resume") is True
    assert queued == 1


@pytest.fixture
def bridge(svc, monkeypatch):
    invoke = AsyncMock(return_value="ok")
    monkeypatch.setattr(FletAndroidNotifications, "_invoke_method", invoke)
    svc.inject_dependencies(SimpleNamespace(platform=PagePlatform.ANDROID), Mock(), Mock())
    return invoke


@pytest.mark.asyncio
@pytest.mark.parametrize("encrypted,unlocked", [(False, False), (False, True), (True, False), (True, True)])
async def test_auth_initialization_controls_notification_privacy(svc, monkeypatch, encrypted, unlocked):
    import app
    from services.notification_service import registry

    monkeypatch.setattr(registry, "get", lambda _: SimpleNamespace(is_available=True, is_unlocked=False))
    monkeypatch.setattr(app, "notification_service", svc)
    reschedule = Mock()
    monkeypatch.setattr(svc, "request_reschedule", reschedule)

    async def initialize():
        assert svc._is_app_locked()

    auth = SimpleNamespace(
        is_initialized=False,
        initialize=AsyncMock(side_effect=initialize),
        is_encryption_enabled=encrypted, is_unlocked=unlocked,
        needs_unlock=encrypted and not unlocked,
        set_unlock_callback=Mock(), set_lock_callback=Mock(), show_unlock_dialog=Mock(),
    )
    await app.TrebnicApp._init_auth(SimpleNamespace(auth_ctrl=auth))
    assert svc._is_app_locked() == (encrypted and not unlocked)
    reschedule.assert_called_once_with("auth_initialized", urgent=True)
    auth.is_encryption_enabled = True
    auth.is_unlocked = False
    assert svc._is_app_locked()
    auth.is_unlocked = True
    assert not svc._is_app_locked()


@pytest.mark.asyncio
@pytest.mark.parametrize("day", ["2026-10-24", "2026-10-25", "2027-03-27", "2027-03-28"])
async def test_scheduled_nudge_preserves_instant_and_actions(svc, bridge, day):
    trigger = datetime.fromisoformat(day + "T09:00:00").replace(tzinfo=ZoneInfo("Europe/Bucharest"))
    task = _make_task(trigger.date(), task_id=7)
    assert await svc._schedule_extension_notification(
        10000, task.title, "Due today", trigger, task.id,
        actions=svc._task_nudge_actions(),
        payload=svc._task_nudge_payload(task, trigger.date()),
    )
    args = bridge.call_args.kwargs["arguments"]
    assert args["scheduled_epoch_ms"] == int(trigger.timestamp() * 1000)
    assert args["time_zone"] == "Europe/Bucharest"
    assert args["match_date_time_components"] is None
    payload = json.loads(args["payload"])
    assert len(payload.pop("action_token")) == 32
    assert payload == {
        "kind": "task_nudge", "task_id": 7, "target_date": day, "due_date": day, "data_generation": db.data_generation,
    }
    assert [a["id"] for a in args["actions"]] == ["task_done", "task_postpone_1d", "task_start"]


@pytest.mark.asyncio
async def test_immediate_digest_reaches_extension(svc, bridge):
    assert await svc._deliver_extension_notification(
        "Trebnic", "One overdue task", notification_id=42,
        actions=[{"id": "open_tasks", "title": "Open"}],
    )
    assert bridge.call_args.kwargs["method_name"] == "show_notification"
    args = bridge.call_args.kwargs["arguments"]
    assert args["id"] == 42
    assert args["style"]["big_text"] == "One overdue task"
    assert args["actions"][0]["id"] == "open_tasks"


@pytest.mark.asyncio
async def test_native_failure_is_not_reported_as_delivery(svc, bridge):
    bridge.return_value = "error:permission denied"
    assert not await svc._deliver_extension_notification("Trebnic", "Test")


@pytest.mark.parametrize("enabled,channels,reply,expected", [
    ("true", "[]", "ok", OverdueDigestResult.SENT),
    ("true", "[]", "error:permission denied", OverdueDigestResult.FAILED),
    ("false", "[]", "ok", OverdueDigestResult.FAILED),
    ("true", '[{"id":"trebnic_reminders","importance":0}]', "ok", OverdueDigestResult.FAILED),
])
async def test_manual_overdue_digest_reports_delivery(svc, bridge, monkeypatch, enabled, channels, reply, expected):
    svc._backend = NotificationBackend.FLET_EXTENSION
    monkeypatch.setattr(svc, "_build_overdue_nudge", AsyncMock(return_value=("Trebnic", "Overdue", None)))
    replies = {"are_notifications_enabled": enabled, "get_notification_channels": channels,
               "show_notification": reply}
    bridge.side_effect = lambda method_name, **kwargs: replies[method_name]
    assert await svc.send_overdue_digest_now() is expected
    methods = [call.kwargs["method_name"] for call in bridge.await_args_list]
    assert ("show_notification" in methods) == (enabled == "true" and channels == "[]")


async def test_manual_overdue_digest_distinguishes_empty_from_read_error(svc, bridge, monkeypatch):
    from database import DatabaseError

    svc._backend = NotificationBackend.FLET_EXTENSION
    monkeypatch.setattr(db, "load_tasks_filtered", AsyncMock(side_effect=[[], DatabaseError("read failed")]))
    assert await svc.send_overdue_digest_now() is OverdueDigestResult.EMPTY
    assert await svc.send_overdue_digest_now() is OverdueDigestResult.FAILED
    bridge.assert_not_awaited()


@pytest.mark.parametrize("action_id", ["task_done", "task_postpone_1d"])
async def test_foreground_notification_action_updates_task(services, svc, monkeypatch, action_id):
    import app
    from api import TrebnicAPI
    from events import AppEvent, event_bus

    due = date.today()
    task = await TrebnicAPI(services).add_task("Reminder", due_date=due)
    monkeypatch.setattr(app, "notification_service", svc)
    monkeypatch.setattr(svc, "_is_app_locked", lambda: False)
    queued = []
    view = SimpleNamespace(page=SimpleNamespace(run_task=queued.append), snack=Mock())
    event_bus.subscribe(AppEvent.NOTIFICATION_TAPPED, lambda data: app.TrebnicApp._on_notification_tapped(view, data))
    payload = json.loads(svc._encode_payload(task.id, svc._task_nudge_payload(task, due)))
    await svc._on_notification_tapped(SimpleNamespace(data=json.dumps({"action_id": action_id, "payload": json.dumps(payload)})))
    assert not queued
    row = await db.load_task_by_id(task.id)
    assert bool(row["is_done"]) == (action_id == "task_done")
    assert row["due_date"] == (due + timedelta(days=1) if action_id == "task_postpone_1d" else due)


async def test_exact_reminder_falls_back_if_android_revokes_permission(svc, bridge):
    bridge.side_effect = ["error:exact_alarms_not_permitted", "ok"]
    assert await svc._schedule_extension_notification(1000001, "Example task", "Reminder",
        datetime.now() + timedelta(days=1), 1, schedule_mode="exact_allow_while_idle")
    assert bridge.call_args_list[0].kwargs["arguments"]["schedule_mode"] == "exact_allow_while_idle"
    assert bridge.call_args_list[1].kwargs["arguments"]["schedule_mode"] == "inexact_allow_while_idle"


@pytest.mark.asyncio
async def test_disabling_notifications_cancels_the_entire_horizon(svc, bridge, monkeypatch, services):
    monkeypatch.setattr(svc, "_is_notifications_enabled", lambda: False)
    expected = {
        base + day * 1000
        for base in (9000, 9001, 9002, 10000, 10001, 10002, 10099, 20000, 20001, 20002, 20099)
        for day in range(7)
    }
    bridge.side_effect = lambda **kw: {
        "get_pending_notifications": json.dumps([{"id": i} for i in expected]),
        "get_active_notifications": '[{"id":9004},{"id":9005},{"id":9003}]',
    }.get(kw["method_name"], "ok")
    assert await svc._schedule_all_digests()
    cancelled = [c.kwargs["arguments"]["id"] for c in bridge.call_args_list if c.kwargs["method_name"] == "cancel"]
    assert cancelled == sorted(expected | {9004, 9005})


@pytest.mark.asyncio
async def test_digest_and_task_alarms_never_replace_each_other(svc, bridge, monkeypatch, services):
    state = services.state
    state.notifications_enabled = True
    state.quiet_hours_start = state.quiet_hours_end = None
    for name in ("daily_digest", "evening_preview", "overdue_nudge", "task_nudge"):
        setattr(state, name + "_time", time(9))
        setattr(state, ("task_nudges" if name == "task_nudge" else name) + "_enabled", True)
    monkeypatch.setattr(db, "load_tasks_filtered", AsyncMock(return_value=[{"id": 1, "title": "Task"}]))
    for name in ("_build_morning_digest", "_build_evening_preview", "_build_overdue_nudge"):
        monkeypatch.setattr(svc, name, AsyncMock(return_value=("Digest", "Tasks", None)))
    monkeypatch.setattr(svc, "_inactivity_tasks", AsyncMock(return_value=[_make_task(date.today())]))
    monkeypatch.setattr(svc, "_load_task_nudge_candidates", AsyncMock(return_value=[
        _make_task(date(2026, 9, 25), task_id=i) for i in range(4)
    ]))
    monkeypatch.setattr(svc, "_is_app_locked", lambda: False)
    monkeypatch.setattr(db, "get_reading_suggestion", AsyncMock(return_value=(7, "Book", datetime.now())))
    await svc._schedule_android_digests(state)
    calls = bridge.call_args_list
    inactivity_count = sum(
        c.kwargs["arguments"]["id"] >= 3000000 for c in calls
    )
    assert inactivity_count in (6, 7)
    assert len(calls) == 51 + inactivity_count
    assert all(c.kwargs["method_name"] == "schedule_notification" for c in calls)
    assert len({c.kwargs["arguments"]["id"] for c in calls}) == 51 + inactivity_count


async def test_start_notification_tracks_the_original_dataset(services, monkeypatch):
    from app import TrebnicApp
    from events import AppEvent, event_bus
    from services.notification_service import notification_service

    task = await TrebnicAPI(services).add_task("Original", due_date=date.today())
    payload = {"task_id": task.id, "data_generation": db.data_generation}
    scheduled, started = [], []
    view = SimpleNamespace(page=SimpleNamespace(run_task=scheduled.append), snack=Mock(),
                           service=services.task, nav_manager=Mock(), state=services.state)
    event_bus.subscribe(AppEvent.TASK_START_TIMER_REQUESTED, lambda task: started.append(task.title))
    locked = False
    monkeypatch.setattr(notification_service, "_is_app_locked", lambda: locked)

    def start(data):
        return TrebnicApp._on_notification_tapped(view, {"action_id": "task_start", "task_id": task.id, "payload": data})

    delayed = start(payload)
    await db.import_all([], [{"id": task.id, "title": "Replacement", "due_date": date.today().isoformat()}], [], [], {})
    await delayed
    for stale in (payload, {}, {"data_generation": True}):
        await start(stale)
    assert not scheduled and not started
    fresh = {**payload, "data_generation": db.data_generation}
    locked = True
    with pytest.raises(RuntimeError, match="unlock"):
        await start(fresh)
    assert not started
    locked = False
    await start(fresh)
    assert started == ["Replacement"]


async def test_failed_desktop_digest_retries_until_sent(services, svc, monkeypatch):
    from database import DatabaseError
    now = datetime.now()
    day = now.date().isoformat()
    send = AsyncMock(side_effect=[False, True])
    monkeypatch.setattr(svc, "_deliver_immediate", send)
    build = AsyncMock(side_effect=[DatabaseError("busy"), ("A", "B", None), ("A", "B", None)])
    args = ("sample", time(0), day, now, build)
    with pytest.raises(DatabaseError):
        await svc._fire_digest_if_due(*args)
    assert not await db.get_setting("last_sample_date")
    await svc._fire_digest_if_due(*args)
    assert not await db.get_setting("last_sample_date")
    await svc._fire_digest_if_due(*args)
    await svc._fire_digest_if_due(*args)
    assert send.await_count == 2 and await db.get_setting("last_sample_date") == day


async def test_desktop_retry_only_failed_nudge(services, svc, monkeypatch):
    today = date.today()
    tasks = [_make_task(today, task_id=i) for i in (101, 102)]
    send = AsyncMock(side_effect=[True, False, True])
    monkeypatch.setattr(svc, "_deliver_immediate", send)
    assert not await svc._deliver_task_nudges_now(tasks, today)
    assert await svc._deliver_task_nudges_now(tasks, today)
    assert [call.kwargs["task_id"] for call in send.await_args_list] == [101, 102, 102]


async def test_custom_reminder_retries_after_failure(services, svc, monkeypatch):
    now = datetime.combine(date.today(), time(19))
    item = _make_task(now.date())
    item.reminder_time = "18:00"
    send = AsyncMock(side_effect=[False, True])
    monkeypatch.setattr(svc, "_custom_reminder_tasks", AsyncMock(return_value=[item]))
    monkeypatch.setattr(svc, "_deliver_immediate", send)
    key = f"last_custom_reminder_{item.id}"
    await svc._fire_custom_reminders(now)
    assert not await db.get_setting(key)
    await svc._fire_custom_reminders(now)
    await svc._fire_custom_reminders(now)
    assert send.await_count == 2 and await db.get_setting(key) == now.date().isoformat()


async def test_inactivity_retry_preserves_prior_success(services, svc, monkeypatch):
    now = datetime.combine(date.today(), time(19))
    items = [_make_task(now.date(), task_id=i) for i in (101, 102)]
    state = SimpleNamespace(quiet_hours_enabled=False, daily_digest_enabled=True, daily_digest_time=time(8))
    send = AsyncMock(side_effect=[True, False, True])
    monkeypatch.setattr(svc, "_inactivity_tasks", AsyncMock(return_value=items))
    monkeypatch.setattr(svc, "_deliver_immediate", send)
    await svc._fire_inactivity_reminder(state, now)
    assert not await db.get_setting("last_inactivity_reminder_date")
    await svc._fire_inactivity_reminder(state, now)
    assert send.await_count == 3
    assert [call.kwargs["task_id"] for call in send.await_args_list] == [101, 102, 102]
    assert await db.get_setting("last_inactivity_reminder_date") == now.date().isoformat()
