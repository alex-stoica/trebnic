from unittest.mock import AsyncMock, Mock

import flet as ft
import pytest

import i18n
from api import TrebnicAPI
from config import color_scheme_roles
from database import DatabaseError, db
from events import AppEvent, event_bus
from services.logic import TaskService
from ui.pages.profile_view import ProfilePage


@pytest.mark.parametrize(("language", "labels"), [
    ("en", ["Classic", "Petrol and gold"]),
    ("ro", ["Clasică", "Petrol și auriu"]),
])
async def test_profile_saves_and_resets_the_color_scheme(services, monkeypatch, language, labels):
    monkeypatch.setattr(i18n, "_current_language", language)
    page = Mock(services=[])
    profile = ProfilePage(page, services.state, services.task, services.settings, Mock(), Mock())
    changed = Mock()
    event_bus.subscribe(AppEvent.COLOR_SCHEME_CHANGED, changed)
    section = profile._build_preferences_section().content
    heading, picker = next(row.controls for row in section.controls if isinstance(row, ft.Row)
                           and isinstance(row.controls[-1], ft.SegmentedButton))
    assert [s.label for s in picker.segments] == labels
    assert picker.selected == ["classic"] and picker.show_selected_icon
    assert heading.size >= picker.style.text_style.size
    schedules = next(c for c in section.controls if isinstance(c, ft.Column))
    switch = schedules.controls[0].controls[-1].content
    await picker.on_change(Mock(data=["petrol_gold"]))
    changed.assert_called_once_with("petrol_gold")
    assert picker.selected == ["petrol_gold"]
    assert switch.active_color == color_scheme_roles("petrol_gold")["primary_fixed"]
    assert (await TaskService.load_state_async()).color_scheme == "petrol_gold"
    reset = section.controls[-1].controls[0]
    reset.on_click(None)
    await page.run_task.call_args.args[0]()
    assert services.state.color_scheme == await db.get_setting("color_scheme") == "classic"
    assert picker.selected == ["classic"]
    assert switch.active_color == color_scheme_roles("classic")["primary_fixed"]
    assert changed.call_args.args == ("classic",)


async def test_failed_color_selection_keeps_previous_theme(services, monkeypatch):
    page = Mock(services=[])
    profile = ProfilePage(page, services.state, services.task, services.settings, Mock(), Mock())
    changed = Mock()
    event_bus.subscribe(AppEvent.COLOR_SCHEME_CHANGED, changed)
    monkeypatch.setattr(db, "set_setting", AsyncMock(side_effect=DatabaseError("write failed")))
    section = profile._build_preferences_section().content
    picker = next(row.controls[-1] for row in section.controls if isinstance(row, ft.Row)
                  and isinstance(row.controls[-1], ft.SegmentedButton))
    picker.selected = ["petrol_gold"]
    await picker.on_change(Mock(data=picker.selected))
    assert picker.selected == ["classic"] and services.state.color_scheme == "classic"
    profile.snack.show.assert_called_once()
    changed.assert_not_called()


async def test_color_preference_survives_backups_and_handles_old_values(services):
    api = TrebnicAPI(services)
    services.state.color_scheme = "petrol_gold"
    await services.settings.save_settings()
    portable = await api.export_data()
    assert portable["settings"]["color_scheme"] == "petrol_gold"
    assert (await db.export_all())["settings"]["color_scheme"] == "petrol_gold"
    await services.task.reset()
    assert services.state.color_scheme == "classic"
    await api.import_data(portable)
    assert services.state.color_scheme == "petrol_gold"
    del portable["settings"]["color_scheme"]
    await api.import_data(portable)
    assert services.state.color_scheme == "classic"
    await db.set_setting("color_scheme", ["unrecognized"])
    await services.task.reload_state_async()
    assert services.state.color_scheme == "classic"


def test_palette_switch_recolors_existing_controls_and_preserves_project_colors():
    from datetime import date
    from config import COLORS, color_scheme_roles
    from models.entities import Project, Task
    from ui.components.timer_widget import TimerWidget
    from ui.pages.calendar_view import CalendarView

    today = date.today()
    project = Project("p", "Project", "P", "#4a9eff")
    task = Task("Task", 0, 0, project.id, today)
    state = Mock(tasks=[task], done_tasks=[])
    state.get_project_by_id.return_value = project
    calendar = CalendarView(Mock(), state, Mock(), Mock())
    header = calendar._create_day_column(today, today).content.controls[0]
    project_chip = calendar._create_chip(task)
    timer = TimerWidget(Mock())
    timer.start("Task")
    timer.update_time(123)
    for scheme, accent, foreground, timer_bg in [
        ("classic", "#4a9eff", "#FFFFFF", "#182334"),
        ("petrol_gold", "#D6A541", "#1F3236", "#183035"),
    ]:
        roles = {key.replace("_", ""): value for key, value in color_scheme_roles(scheme).items()}
        assert roles[header.bgcolor] == accent
        assert roles[header.content.controls[0].color] == foreground
        assert roles[timer.card.bgcolor] == timer_bg and timer.visible
        assert project_chip.border.left.color == project.color == COLORS["tracked"] == "#4a9eff"
        assert project_chip.bgcolor == COLORS["input_bg"]
