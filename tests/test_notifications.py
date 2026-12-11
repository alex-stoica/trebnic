"""Notification helpers and extension integration tests."""
import asyncio
import json
from datetime import date, datetime, time, timedelta
from unittest.mock import AsyncMock, Mock
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from i18n import t
from models.entities import Task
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


def test_task_nudge_payload_shape(svc: NotificationService) -> None:
    target = date(2026, 5, 2)
    task = _make_task(due=target, task_id=7)
    payload = svc._task_nudge_payload(task, target)
    assert len(payload.pop("action_token")) == 32
    assert payload == {"kind": "task_nudge", "task_id": 7, "target_date": target.isoformat(),
                       "due_date": target.isoformat(), "data_generation": db.data_generation}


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
    target = (now + timedelta(hours=offset)).time()
    trigger = svc._next_trigger_time(target)
    assert trigger == datetime.combine(now.date() + timedelta(days=day_delta), target)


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
    svc._flet_notifications = FletAndroidNotifications()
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
    payload = svc._task_nudge_payload(task, due)
    svc._on_notification_tapped(SimpleNamespace(data=json.dumps({"action_id": action_id, "payload": json.dumps(payload)})))
    dispatch, = queued
    await dispatch()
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
    await svc._schedule_all_digests()
    calls = bridge.call_args_list
    assert all(c.kwargs["method_name"] == "cancel" for c in calls)
    cancelled = {c.kwargs["arguments"]["id"] for c in calls}
    expected = {
        base + day * 1000
        for base in (9000, 9001, 9002, 10000, 10001, 10002, 10099, 20000, 20001, 20002, 20099)
        for day in range(7)
    }
    assert cancelled == expected


@pytest.mark.asyncio
async def test_digest_and_task_alarms_never_replace_each_other(svc, bridge, monkeypatch, services):
    state = SimpleNamespace()
    for name in ("daily_digest", "evening_preview", "overdue_nudge", "task_nudge"):
        setattr(state, name + "_time", time(9))
        setattr(state, ("task_nudges" if name == "task_nudge" else name) + "_enabled", True)
    monkeypatch.setattr(db, "load_tasks_filtered", AsyncMock(return_value=[{"id": 1}]))
    for name in ("_build_morning_digest", "_build_evening_preview", "_build_overdue_nudge"):
        monkeypatch.setattr(svc, name, AsyncMock(return_value=("Digest", "Tasks", None)))
    monkeypatch.setattr(svc, "_inactivity_tasks", AsyncMock(return_value=[_make_task(date.today())]))
    monkeypatch.setattr(svc, "_load_task_nudge_candidates", AsyncMock(return_value=[
        _make_task(date(2026, 9, 25), task_id=i) for i in range(4)
    ]))
    monkeypatch.setattr(svc, "_is_app_locked", lambda: False)
    await svc._schedule_android_digests(state)
    calls = bridge.call_args_list
    inactivity_count = sum(
        c.kwargs["arguments"]["id"] >= 3000000 for c in calls
    )
    assert inactivity_count in (6, 7)
    assert len(calls) == 49 + inactivity_count
    assert all(c.kwargs["method_name"] == "schedule_notification" for c in calls)
    assert len({c.kwargs["arguments"]["id"] for c in calls}) == 49 + inactivity_count


async def test_start_notification_tracks_the_original_dataset(services, monkeypatch):
    from api import TrebnicAPI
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
        TrebnicApp._on_notification_tapped(view, {"action_id": "task_start", "task_id": task.id, "payload": data})

    start(payload)
    await db.import_all([], [{"id": task.id, "title": "Replacement", "due_date": date.today().isoformat()}], [], [], {})
    await scheduled.pop()()
    for stale in (payload, {}, {"data_generation": True}):
        start(stale)
    assert not scheduled and not started
    fresh = {**payload, "data_generation": db.data_generation}
    locked = True
    start(fresh)
    await scheduled.pop()()
    assert not started
    locked = False
    start(fresh)
    await scheduled.pop()()
    assert started == ["Replacement"]
