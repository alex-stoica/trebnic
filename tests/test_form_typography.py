from datetime import datetime
from unittest.mock import Mock

import flet as ft
import pytest

import i18n

from i18n import t
from models.entities import AppState, Project, Task
from ui.app_initializer import AppInitializer
from ui.dialogs.project_dialogs import ProjectDialogs
from ui.dialogs.task_details import TaskDetailsPanel
from ui.dialogs.task_dialogs import TaskDialogs
from ui.pages.task_view import TasksView
from ui.pages.time_entries_view import TimeEntriesView


@pytest.mark.parametrize("minutes", [0, 35])
def test_quick_capture_estimate_stays_below_its_heading(minutes):
    page = Mock()
    view = TasksView(page, AppState(), Mock(), Mock())
    view.pending_details["estimated_minutes"] = minutes
    view._open_details(None)
    controls = page.show_dialog.call_args.args[0].content.content.controls
    heading = next(c for c in controls if isinstance(c, ft.Text) and c.value == t("estimated_time"))
    value = controls[controls.index(heading) + 1].controls[1]
    assert (value.value == t("not_estimated")) == (minutes == 0)
    assert value.size < heading.size


def test_task_editor_values_fit_floating_and_inline_labels():
    page = Mock(height=720)
    AppInitializer(page)._setup_page()
    theme = page.theme
    decoration = theme.input_decoration_theme
    task = Task("Example", 0, 0, None, None)
    panel = TaskDetailsPanel(page, AppState(), Mock(), task, Mock())
    panel.open()
    for field in (panel.title, panel.estimate, panel.project, panel.notes, panel.frequency,
                  panel.interval, panel.until, panel.reminder):
        dropdown = isinstance(field, ft.Dropdown)
        field_theme = theme.dropdown_theme if dropdown else theme.text_field_theme
        value_size = field.text_size or field_theme.text_style.size
        hint_size = (field.hint_style or decoration.hint_style).size
        label_size = (field.label_style or decoration.label_style).size
        floating_style = field.label_style if dropdown and field.label_style else decoration.floating_label_style
        floated = floating_style.size * 0.75
        assert panel.dialog.title.size >= label_size >= max(value_size, hint_size)
        assert floated >= max(value_size, hint_size)


@pytest.mark.parametrize("language", ["en", "ro"])
def test_project_assignment_in_create_and_edit_forms(monkeypatch, language):
    monkeypatch.setattr(i18n, "_current_language", language)
    page = Mock(height=720)
    project = Project("causal", "Cauzalitate", "🎛️", "blue")
    state = AppState(projects=[project], selected_projects={project.id})
    capture = TasksView(page, state, Mock(), Mock())
    capture.build()
    capture._open_details(None)
    dialog = page.show_dialog.call_args.args[0]
    new = next(row.controls[0] for row in dialog.content.content.controls
               if isinstance(row, ft.Row) and isinstance(row.controls[0], ft.Dropdown))
    task = Task("Example", 0, 0, project.id, None)
    existing = TaskDetailsPanel(page, state, Mock(), task, Mock()).project
    for field in (new, existing):
        assert field.label == t("assign_to_project") and field.value == project.id
        assert [(option.key, option.text) for option in field.options] == [
            ("", t("no_project")), (project.id, project.name),
        ]
        marker = field.options[1].leading_icon
        assert marker.content.value == project.icon and marker.border.left.color == project.color
    new.value = ""
    dialog.actions[-1].on_click(None)
    assert capture._resolved_project() is None


def test_stats_cards_and_time_editor_keep_values_under_labels():
    page = Mock()
    state = AppState(is_mobile=True)
    task = Task("Example", 0, 0, None, None, id=1)
    dialogs = TaskDialogs(page, state, Mock(), Mock(), Mock())
    dialogs._show_stats_dialog(task, [])
    cards = page.show_dialog.call_args.args[0].content.content.controls
    metrics = cards[0].content.controls
    assert len(metrics) == 3
    for metric in metrics:
        label_row, value = metric.controls
        assert label_row.controls[0].size == 14
        assert label_row.controls[1].size == value.size == 12

    history = TimeEntriesView(page, state, Mock(), Mock(), Mock(), Mock())
    history.build()
    stats = history._build_stats_summary([], [])
    for card in stats.content.controls:
        label_row, value, *details = card.content.controls
        assert history._header_text.size >= label_row.controls[1].size >= value.size
        assert all(text.size <= value.size for text in details)
    history.open_entry_editor(task_id=task.id)
    start, end, _, duration, _ = page.show_dialog.call_args.args[0].content.content.controls
    assert start.controls[0].size == end.controls[0].size >= duration.controls[2].size
    assert duration.controls[1].size >= duration.controls[2].size


@pytest.mark.parametrize(("language", "reward"), [("en", "+0.33 p"), ("ro", "+0,33 p")])
def test_stats_dates_and_completion_points_in_each_language(monkeypatch, language, reward):
    monkeypatch.setattr(i18n, "_current_language", language)
    page = Mock(height=720)
    task = Task("Example", 0, 300, None, None, id=1, completed_at=datetime(2026, 12, 6, 10))
    state = AppState(done_tasks=[task])
    dialogs = TaskDialogs(page, state, Mock(), Mock(), Mock())
    dialogs._show_stats_dialog(task, [])
    cards = page.show_dialog.call_args.args[0].content.content.controls
    assert cards[0].content.controls[0].controls[0].controls[1].value == {"ro": "Petrecut", "en": "Spent"}[language]
    dates = cards[-1].content.controls
    created, completed = [row.controls[1].controls for row in dates]
    assert [v.value for v in created] == [t("creation_date"), t("date_not_recorded")]
    assert completed[0].value == t("completion_date")
    task.created_at = datetime(2026, 12, 5, 9)
    dialogs._show_stats_dialog(task, [])
    dates = page.show_dialog.call_args.args[0].content.content.controls[-1].content.controls
    assert dates[0].controls[1].controls[1].value == i18n.format_date(task.created_at, "%b %d, %Y %H:%M")
    panel = TaskDetailsPanel(page, state, Mock(), task, Mock())
    panel.open()
    assert panel.dialog.content.content.controls[1].value.startswith(reward)
    assert i18n.format_points(10) == "10"


@pytest.mark.parametrize("language", ["en", "ro"])
def test_project_picker_labels_can_use_the_full_row(monkeypatch, language):
    monkeypatch.setattr(i18n, "_current_language", language)
    form = ProjectDialogs(Mock(), AppState(), Mock(), Mock())._build_main_content()
    assert isinstance(form.controls[0], ft.TextField) and form.controls[0].label == t("project_name")
    for picker, key in zip(form.controls[1:3], ("icon_label", "color_label")):
        row = picker.content
        label = row.controls[0]
        assert picker.on_click and row.wrap
        assert label.value == t(key) and label.no_wrap and label.width is None
