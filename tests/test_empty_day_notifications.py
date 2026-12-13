from datetime import date, time, timedelta
from unittest.mock import AsyncMock

from api import TrebnicAPI
from config import DIGEST_NOTIFICATION_ID, NOTIFICATION_HORIZON_STRIDE
from database import DatabaseError, db
from i18n import t
from services.notification_service import NotificationService


async def test_empty_day_schedules_only_morning_message(services, monkeypatch):
    NotificationService.reset_instance()
    svc = NotificationService()
    state = services.state
    state.daily_digest_enabled = state.evening_preview_enabled = state.overdue_nudge_enabled = True
    state.daily_digest_time = state.evening_preview_time = state.overdue_nudge_time = time(8)
    state.task_nudges_enabled = False
    schedule = AsyncMock(return_value=True)
    monkeypatch.setattr(svc, "_schedule_extension_notification", schedule)
    monkeypatch.setattr(svc, "_schedule_custom_reminders", AsyncMock())
    monkeypatch.setattr(svc, "_schedule_inactivity_reminders", AsyncMock())
    await svc._schedule_android_digests(state)
    assert schedule.await_count == 7
    for offset, call in enumerate(schedule.call_args_list):
        assert call.args[0] == DIGEST_NOTIFICATION_ID + offset * NOTIFICATION_HORIZON_STRIDE
        assert call.args[2] == t("no_tasks_today_reminder")


async def test_empty_message_tracks_each_day_and_task_changes(services):
    NotificationService.reset_instance()
    svc = NotificationService()
    api = TrebnicAPI(services)
    today = date.today()
    tomorrow = today + timedelta(days=1)
    await api.add_task("Tomorrow", due_date=tomorrow)
    assert (await svc._build_morning_digest(today))[1] == t("no_tasks_today_reminder")
    assert (await svc._build_morning_digest(tomorrow))[1] == t("tasks_due_today").replace("{count}", "1")
    task = await api.add_task("Today", due_date=today)
    assert (await svc._build_morning_digest(today))[1] == t("tasks_due_today").replace("{count}", "1")
    await api.complete_task(task)
    assert (await svc._build_morning_digest(today))[1] == t("no_tasks_today_reminder")


async def test_database_failure_is_not_reported_as_empty_day(monkeypatch):
    NotificationService.reset_instance()
    svc = NotificationService()
    monkeypatch.setattr(db, "load_tasks_filtered", AsyncMock(side_effect=DatabaseError("unavailable")))
    assert await svc._build_morning_digest() is None
