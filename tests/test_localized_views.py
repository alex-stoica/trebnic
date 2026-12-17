from datetime import date, datetime, timedelta
import json
from unittest.mock import AsyncMock, MagicMock, Mock

import flet as ft
import pytest

import i18n
from models.entities import AppState, Project, Task
from services.claude_service import ClaudeService
from services.crypto import LOCKED_PLACEHOLDER
from ui.pages.chat_view import ChatView
from ui.pages.feedback_view import FeedbackPage
from ui.pages.profile_view import ProfilePage
from ui.pages.time_entries_view import TimeEntriesView


def test_nested_sessions_count_only_time_covered_by_the_clock():
    view = TimeEntriesView.__new__(TimeEntriesView)
    entries = [Mock(start_time=datetime(2026, 1, 1, a), end_time=datetime(2026, 1, 1, b))
               for a, b in [(12, 13), (10, 11), (9, 13)]]
    assert view._calculate_gaps(entries) == []
    assert view._covered_seconds(entries) == 4 * 3600


def profile(state):
    return ProfilePage(Mock(services=[], height=680), state, Mock(), Mock(), Mock(), Mock())


@pytest.mark.parametrize(("lang", "month", "weekday"), [
    ("en", "Jul", "Monday"), ("ro", "iul", "luni"),
])
def test_time_history_uses_active_language(monkeypatch, lang, month, weekday):
    monkeypatch.setattr(i18n, "_current_language", lang)
    day = datetime(2025, 7, 7)
    view = TimeEntriesView.__new__(TimeEntriesView)
    assert month.lower() in view._format_date(day).lower()
    assert weekday.lower() in view._format_date_header(day).lower()


@pytest.mark.parametrize("lang", ["en", "ro"])
def test_feedback_email_uses_current_language(monkeypatch, lang):
    monkeypatch.setattr(i18n, "_current_language", lang)
    request = MagicMock()
    request.return_value.__enter__.return_value.status = 200
    monkeypatch.setattr("urllib.request.urlopen", request)
    category = i18n.t("issue")
    assert FeedbackPage._send_http("test", "test@example.invalid", category, "A < B") is None
    email = json.loads(request.call_args.args[0].data)
    assert email["subject"] == f"[{category}] {i18n.t('feedback_email_subject')}"
    for key in ("feedback_email_heading", "category", "message", "feedback_email_footer"):
        assert i18n.t(key) in email["html"]
    assert "A &lt; B" in email["html"]


@pytest.mark.parametrize("lang", ["ro", "en"])
async def test_chat_action_localizes_labels_and_preserves_task_title(monkeypatch, lang, services):
    monkeypatch.setattr(i18n, "_current_language", lang)
    from api import TrebnicAPI
    api = TrebnicAPI(services)
    task = await api.add_task("today")
    service = ClaudeService(api)
    result, action = await service._dispatch("set_due_date", {"task_id": task.id}, services.state)
    assert json.loads(result)["due_date"] == "none"
    assert action["detail"] == f"today → {i18n.t('none_date')}"
    view = ChatView.__new__(ChatView)
    chip = view._tool_action_chip(**action)
    assert chip.content.controls[1].value == f"{i18n.t('due_updated_chat')}: {action['detail']}"
    _, action = await service._dispatch("clear_recurrence", {"task_id": task.id}, services.state)
    assert action["action_key"] == "recurrence_cleared_chat"


def test_project_summary_uses_worked_time_and_shows_ties(monkeypatch):
    monkeypatch.setattr(i18n, "_current_language", "en")
    state = AppState(projects=[Project("a", "Alpha", "", "blue"), Project("b", "Beta", "", "green")])
    view = profile(state)
    assert view._project_time_summary() == i18n.t("profile_no_project_time")
    state.tasks = [Task("Sample", 3600, 0, "b", None)]
    state.done_tasks = [Task("Sample", 600, 0, "a", None) for _ in range(3)]
    assert view._project_time_summary().startswith("Beta ·")
    state.done_tasks.append(Task("Sample", 1800, 0, "a", None))
    assert "Alpha, Beta" in view._project_time_summary()
    state.projects[1].name = LOCKED_PLACEHOLDER
    assert LOCKED_PLACEHOLDER not in view._project_time_summary()


def test_completed_card_opens_full_sorted_history_and_masks_locked_titles(monkeypatch):
    monkeypatch.setattr(i18n, "_current_language", "en")
    base = datetime(2025, 1, 1)
    state = AppState(projects=[Project("locked", LOCKED_PLACEHOLDER, "", "blue")])
    state.done_tasks = [
        Task(str(i), 0, 0, None, date(2025, 1, 1), id=i, completed_at=base + timedelta(days=i))
        for i in range(24)
    ]
    state.done_tasks.extend([
        Task("Hidden sample", 0, 0, "locked", None, id=25, completed_at=base + timedelta(days=25)),
        Task("Old sample", 0, 0, None, None, id=26),
        Task("Failed sample", 0, 0, None, None, id=27, is_failed=True),
    ])
    view = profile(state)
    cards = view.build().controls
    card = next(c for c in cards if isinstance(c, ft.Container) and isinstance(c.content, ft.Row)
                and any(isinstance(col, ft.Column) and isinstance(col.controls[0], ft.Text)
                        and col.controls[0].value == i18n.t("tasks_completed")
                        for col in c.content.controls))
    assert card.content.controls[1].controls[1].value == "26"
    card.on_click(None)
    dialog = view.page.show_dialog.call_args.args[0]
    assert isinstance(dialog.content.content, ft.ListView) and dialog.content.height > 0
    rows = dialog.content.content.controls
    assert len(rows) == 26
    assert rows[0].title.value == i18n.t("encrypted")
    assert [r.title.value for r in rows[1:-1]] == [str(i) for i in reversed(range(24))]
    assert rows[-1].title.value == "Old sample"
    assert i18n.t("missing_completion_date") in rows[-1].subtitle.value


async def test_timeline_uses_chronological_sessions(services):
    task = await services.task.add_task("work")
    services.state.viewing_task_id = task.id
    for hour in (9, 11):
        start = datetime(2025, 1, 1, hour)
        await services.time_entry.add_manual_entry(task.id, start, start + timedelta(hours=1))
    view = TimeEntriesView(Mock(), services.state, services.task, services.time_entry, Mock(), Mock())
    view._entries_container = ft.Column()
    await view._refresh_async()
    stats = view._entries_container.controls[0].content.controls
    assert stats[2].content.controls[1].value == "67%"
