import asyncio
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from api import TrebnicAPI
from config import NavItem, UNASSIGNED_REVIEW_NOTIFICATION_ID
from database import db
from services.notification_service import NotificationBackend, NotificationService


@pytest.fixture
def review(services, monkeypatch):
    NotificationService.reset_instance()
    svc = NotificationService()
    svc._get_state = lambda: services.state
    services.state.notifications_enabled = True
    monkeypatch.setattr(svc, "_is_app_locked", lambda: False)
    monkeypatch.setattr(svc, "_schedule_extension_notification", AsyncMock(return_value=True))
    monkeypatch.setattr(svc, "_cancel_extension_notification", AsyncMock())
    monkeypatch.setattr(svc, "_deliver_immediate", AsyncMock())
    return svc


async def test_review_filters_all_dates_and_updates_after_assignment(services, review):
    api = TrebnicAPI(services)
    targets = [await api.add_task(title, due_date=due) for title, due in (
        ("Past", date.today() - timedelta(days=10)),
        ("Future", date.today() + timedelta(days=60)), ("No date", None),
    )]
    assigned = await api.add_task("Assigned", project_id="work")
    done = await api.add_task("Done")
    await api.complete_task(done)
    pending, history = await services.task.get_filtered_tasks(nav=NavItem.UNASSIGNED)
    assert {task.id for task in pending} == {task.id for task in targets}
    assert not history
    content = await review._unassigned_review_content()
    assert all(task.title in content["body"] for task in targets)
    assert assigned.title not in content["body"] and done.title not in content["body"]
    for task in targets:
        await services.task.assign_project(task, "work")
    assert await review._unassigned_review_content() is None
    assert await services.task.get_filtered_tasks(nav=NavItem.UNASSIGNED) == ([], [])


async def test_rescheduling_keeps_one_alarm_and_persistent_slot(services, review):
    await TrebnicAPI(services).add_task("Organize")
    before = datetime.now()
    for _ in range(3):
        await review._schedule_unassigned_review(services.state)
    calls = review._schedule_extension_notification.call_args_list
    triggers = {call.kwargs["scheduled_time"] for call in calls}
    assert len(triggers) == 1
    trigger = triggers.pop()
    assert trigger >= before + timedelta(days=7)
    assert trigger.time() == time(18)
    assert {call.kwargs["notification_id"] for call in calls} == {UNASSIGNED_REVIEW_NOTIFICATION_ID}
    for call in calls:
        assert call.kwargs["payload"] == {"kind": "unassigned_review"}
        assert call.kwargs["actions"][0]["shows_user_interface"]
    NotificationService.reset_instance()
    restarted = NotificationService()
    assert await restarted._review_slot(before, services.state, skip_missed=True) == trigger


async def test_elapsed_android_slot_advances_without_catchup(services, review):
    now = datetime(2026, 11, 25, 19)
    old = now - timedelta(days=45, hours=1)
    await db.set_setting("unassigned_review_at", old.isoformat())
    slot = await review._review_slot(now, services.state, skip_missed=True)
    assert slot > now
    assert (slot - old).days % 14 == 0
    assert await review._review_slot(now + timedelta(minutes=5), services.state, skip_missed=True) == slot


async def test_desktop_fires_once_and_skips_stale_reminder(services, review):
    await TrebnicAPI(services).add_task("Organize")
    now = datetime(2026, 11, 25, 18)
    await db.set_setting("unassigned_review_at", now.isoformat())
    await review._fire_unassigned_review(services.state, now)
    await review._fire_unassigned_review(services.state, now + timedelta(minutes=1))
    review._deliver_immediate.assert_awaited_once()
    next_slot = datetime.fromisoformat(await db.get_setting("unassigned_review_at", ""))
    assert next_slot >= now + timedelta(days=14)
    review._deliver_immediate.reset_mock()
    await db.set_setting("unassigned_review_at", (now - timedelta(days=1)).isoformat())
    await review._fire_unassigned_review(services.state, now)
    review._deliver_immediate.assert_not_awaited()


@pytest.mark.parametrize("start,end,expected", [
    (time(17), time(9), datetime(2026, 11, 26, 9)),
    (time(15), time(20), datetime(2026, 11, 25, 20)),
    (time(22), time(7), datetime(2026, 11, 25, 18)),
])
def test_review_respects_quiet_hours(start, end, expected):
    state = SimpleNamespace(quiet_hours_enabled=True, quiet_hours_start=start, quiet_hours_end=end)
    assert NotificationService._allowed_time(datetime(2026, 11, 25, 18), state) == expected


async def test_locked_content_hides_titles_and_disabled_schedules_nothing(services, review, monkeypatch):
    await TrebnicAPI(services).add_task("Private title")
    monkeypatch.setattr(review, "_is_app_locked", lambda: True)
    content = await review._unassigned_review_content()
    assert "Private title" not in str(content)
    services.state.notifications_enabled = False
    await review._schedule_unassigned_review(services.state)
    await review._fire_unassigned_review(services.state, datetime.now())
    review._schedule_extension_notification.assert_not_awaited()
    review._deliver_immediate.assert_not_awaited()


async def test_empty_review_cancels_existing_alarm(services, review, monkeypatch):
    review._backend = NotificationBackend.FLET_EXTENSION
    for method in ("_cancel_all_digest_alarms", "_cancel_all_task_nudge_alarms",
                   "_cancel_custom_reminders", "_cancel_inactivity_reminders"):
        monkeypatch.setattr(review, method, AsyncMock())
    monkeypatch.setattr(review, "_schedule_android_digests", review._schedule_unassigned_review)
    await review._schedule_all_digests()
    review._cancel_extension_notification.assert_any_await(UNASSIGNED_REVIEW_NOTIFICATION_ID)
    review._schedule_extension_notification.assert_not_awaited()


@pytest.mark.parametrize("data", [
    {"action_id": "open_unassigned"}, {"payload": {"kind": "unassigned_review"}},
])
async def test_tap_opens_unassigned_view_and_refreshes_schedule(services, review, monkeypatch, data):
    import app
    monkeypatch.setattr(app, "notification_service", review)
    monkeypatch.setattr(review, "reschedule_digests", AsyncMock())
    view = SimpleNamespace(nav_manager=Mock(), page=Mock(), tasks_view=SimpleNamespace(_refresh_async=AsyncMock()))
    await app.TrebnicApp._on_notification_tapped(view, data)
    view.nav_manager.select_nav.assert_called_once_with(NavItem.UNASSIGNED)
    view.tasks_view._refresh_async.assert_awaited_once()
    review.reschedule_digests.assert_awaited_once()


async def test_late_today_query_cannot_overwrite_review_list(services, monkeypatch):
    from ui.pages.task_view import TasksView
    api = TrebnicAPI(services)
    await api.add_task("Today assigned", due_date=date.today(), project_id="work")
    future = await api.add_task("Future unassigned", due_date=date.today() + timedelta(days=30))
    view = TasksView(Mock(), services.state, services.task, Mock())
    view.build()
    entered, release = asyncio.Event(), asyncio.Event()
    original = services.task.get_filtered_tasks

    async def delayed_query():
        is_today = services.state.selected_nav == NavItem.TODAY
        result = await original()
        if is_today:
            entered.set()
            await release.wait()
        return result

    monkeypatch.setattr(services.task, "get_filtered_tasks", delayed_query)
    previous = asyncio.create_task(view._refresh_async())
    await entered.wait()
    services.state.selected_nav = NavItem.UNASSIGNED
    await view._refresh_async()
    release.set()
    await previous
    assert [tile.data for tile in view.task_list.controls] == [future.id]
    assert not view.done_list.controls
