from datetime import time
from unittest.mock import AsyncMock, Mock

import flet as ft
import pytest

from database import db
from api import TrebnicAPI
from i18n import t
from ui.pages.profile_view import ProfilePage, notification_service


@pytest.mark.parametrize("setting", [
    "task_nudge_time", "daily_digest_time", "evening_preview_time", "overdue_nudge_time",
])
async def test_reminder_time_displays_and_saves_minutes(services, monkeypatch, setting):
    initial = time(9, 37)
    setattr(services.state, setting, initial)
    page = Mock(services=[])
    profile = ProfilePage(page, services.state, services.task, Mock(), Mock(), Mock())
    panel = profile._build_preferences_section()
    schedules = next(item for item in panel.content.controls if isinstance(item, ft.Column))
    row, = [row for row in schedules.controls if isinstance(row, ft.Row) and
            any(isinstance(item, ft.TextButton) and item.content == "09:37" for item in row.controls)]
    captions, button, _ = row.controls
    title, description = captions.controls
    assert title.size >= max(button.style.text_style.size, description.size)
    button.on_click(None)
    picker = page.show_dialog.call_args.args[0]
    assert picker.value == initial
    assert picker.hour_format == ft.TimePickerHourFormat.H24
    page.run_task.assert_not_called()

    reschedule = AsyncMock()
    monkeypatch.setattr(notification_service, "reschedule_digests", reschedule)
    picker.value = time(23, 45)
    picker.on_change(Mock(control=picker))
    persist, = page.run_task.call_args.args
    await persist()
    assert getattr(services.state, setting) == time(23, 45)
    assert button.content == await db.get_setting(setting) == "23:45"
    reschedule.assert_awaited_once()


async def test_sleep_hours_survive_restart_and_backup(services, monkeypatch):
    state = services.state
    page = Mock(services=[])
    profile = ProfilePage(page, state, services.task, services.settings, Mock(), Mock())
    schedules = next(c for c in profile._build_preferences_section().content.controls if isinstance(c, ft.Column))
    switch = next(row.controls[-1].content for row in schedules.controls if isinstance(row, ft.Row)
                  and row.controls[0].controls[0].value == t("quiet_hours_enabled"))
    times = next(c for c in schedules.controls if isinstance(c, ft.Column))
    reschedule = AsyncMock()
    monkeypatch.setattr(notification_service, "reschedule_digests", reschedule)
    for row, selected in zip(times.controls, [time(23, 15), time(8, 45)]):
        button = row.controls[-1]
        button.on_click(None)
        picker = page.show_dialog.call_args.args[0]
        picker.value = selected
        picker.on_change(Mock(control=picker))
        await page.run_task.call_args.args[0]()
    switch.value = False
    switch.on_change(Mock(control=switch))
    await page.run_task.call_args.args[0]()
    assert not times.visible
    assert reschedule.await_count == 3
    await services.task.reload_state_async()
    assert (state.quiet_hours_enabled, state.quiet_hours_start, state.quiet_hours_end) == (
        False, time(23, 15), time(8, 45))
    api = TrebnicAPI(services)
    snapshot = await api.export_data()
    snapshot["settings"]["quiet_hours_enabled"] = True
    await api.import_data(snapshot)
    assert (state.quiet_hours_enabled, state.quiet_hours_start, state.quiet_hours_end) == (
        True, time(23, 15), time(8, 45))


async def test_failed_alarm_cleanup_warns_without_undoing_disable(services, monkeypatch):
    state = services.state
    state.notifications_enabled = True
    page, snack = Mock(services=[]), Mock()
    panel = ProfilePage(page, state, services.task, services.settings, snack, Mock())._build_preferences_section()
    switch = next(row.controls[-1].content for row in panel.content.controls if isinstance(row, ft.Row)
                  and isinstance(row.controls[-1], ft.Container)
                  and isinstance(row.controls[-1].content, ft.Switch)
                  and row.controls[-1].content.tooltip == t("notifications_enabled"))
    monkeypatch.setattr(notification_service, "reschedule_digests", AsyncMock(return_value=False))
    switch.value = False
    switch.on_change(Mock(control=switch))
    await page.run_task.call_args.args[0]()
    assert state.notifications_enabled is False
    assert await db.get_setting("notifications_enabled") is False
    assert snack.show.call_args.args[0] == t("notification_retry")
