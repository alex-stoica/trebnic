from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from api import TrebnicAPI
from config import NavItem, RecurrenceFrequency
from database import DatabaseError, db
from ui.pages.note_editor_view import refine_note
from ui import session_lock


async def test_late_daily_task_preserves_interval(services):
    api = TrebnicAPI(services)
    today = date.today()
    for interval, days in [(1, 1), (3, 2)]:
        task = await api.add_task("Late", due_date=today - timedelta(days=10))
        await api.set_recurrence(task, RecurrenceFrequency.DAYS, interval=interval)
        child = await api.complete_task(task)
        assert child.due_date == today + timedelta(days=days)
        assert await services.task.uncomplete_task(task)
        assert await db.load_task_by_id(child.id) is None


async def test_done_limit_selects_latest_by_completion(services):
    api = TrebnicAPI(services)
    now = datetime.now()
    for index in range(55):
        task = await api.add_task(str(index))
        await api.complete_task(task, ended_at=now - timedelta(minutes=abs(index - 27)))
    _, done = await services.task.get_filtered_tasks(nav=NavItem.INBOX)
    assert len(done) == 50 and done[0].title == "27"
    assert all(2 <= int(item.title) <= 52 for item in done)


@pytest.mark.parametrize("series", [True, False])
async def test_restore_delete_with_time(services, series):
    api = TrebnicAPI(services)
    task = await api.add_task("Tracked")
    await api.log_time(task, 120)
    if series:
        await api.set_recurrence(task, RecurrenceFrequency.DAYS)
        await api.complete_task(task)
    before = await db.load_tasks()
    snapshot = await services.task.delete_for_undo(task, series=series)
    assert not await db.load_tasks()
    await services.task.restore_deleted(snapshot)
    assert await db.load_tasks() == before
    assert len(await db.load_time_entries_for_task(task.id)) == 1
    with pytest.raises(DatabaseError):
        await services.task.restore_deleted(snapshot)


@pytest.mark.parametrize("stop,text", [("max_tokens", "partial"), ("end_turn", " "), (None, "bad")])
async def test_incomplete_refine(monkeypatch, stop, text):
    monkeypatch.setattr(db, "get_setting", AsyncMock(return_value="local"))
    response = httpx.Response(200, request=httpx.Request("POST", "https://example.org"),
                              json={"stop_reason": stop, "content": [{"type": "text", "text": text}]})
    post = AsyncMock(return_value=response)
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    with pytest.raises(ValueError):
        await refine_note("unchanged", "edit")
    post.assert_awaited_once()


async def test_suspended_loop_and_duplicate_background_events(monkeypatch):
    now = 0
    monkeypatch.setattr(session_lock, "seconds", lambda: now)
    lock = AsyncMock()
    session = session_lock.SessionLock(lock)
    session.suspend()
    now = 290
    session.suspend()
    now = 301
    await session.resume()
    lock.assert_awaited_once()
    session.suspend()
    now += 10
    await session.resume()
    lock.assert_awaited_once()


async def test_idle_uses_last_input(monkeypatch):
    now = 0
    monkeypatch.setattr(session_lock, "seconds", lambda: now)
    monkeypatch.setattr(session_lock, "AUTO_LOCK_TIMEOUT", 30)
    lock = AsyncMock()
    session = session_lock.SessionLock(lock)
    now = 20
    session.activity()
    now = 51
    await session.resume()
    session.cancel()
    lock.assert_awaited_once()


async def test_overlapping_time_entries(services):
    task = await TrebnicAPI(services).add_task("Task")
    end = datetime.now()
    start = end - timedelta(minutes=10)
    await services.time_entry.add_manual_entry(task.id, start, end)
    entry, = await services.time_entry.load_time_entries_for_task(task.id)
    assert not await services.time_entry.overlaps(start, end, entry.id)
    assert not await services.time_entry.overlaps(end, end + timedelta(seconds=1))
    assert await services.time_entry.overlaps(start, end)


async def test_search_across_tasks_and_notes(services):
    from ui.dialogs.search import open_search
    task = await TrebnicAPI(services).add_task("Task")
    await services.task.append_note(task, "Pădure")
    await db.save_daily_note(date.today(), "PĂDURE")
    app = SimpleNamespace(page=Mock(), auth_ctrl=SimpleNamespace(needs_unlock=False),
                          note_editor_view=AsyncMock(), notes_view=Mock())
    await open_search(app)
    field, results = app.page.show_dialog.call_args.args[0].content.controls
    field.value = "pădure"
    await field.on_change(SimpleNamespace(control=field))
    assert len(results.controls) == 2
    results.controls[-1].on_click(None)
    app.notes_view.open_editor.assert_called_once_with(date.today())


async def test_backdated_completion_can_be_reopened(services):
    api = TrebnicAPI(services)
    old = datetime.now() - timedelta(days=10)
    task = await api.add_task("Late", due_date=old.date())
    await api.set_recurrence(task, RecurrenceFrequency.DAYS)
    child = await api.complete_task(task, ended_at=old)
    assert child.due_date > date.today()
    assert await services.task.uncomplete_task(task)
    assert await db.load_task_by_id(child.id) is None


async def test_lock_covers_content_and_requires_password():
    from app import TrebnicApp

    page = Mock(overlay=[])
    page.pop_dialog.side_effect = [Mock(), None]
    app = SimpleNamespace(page=page, _root=Mock(), drawer=Mock(), snack=Mock(),
                          auth_ctrl=Mock(is_encryption_enabled=True, is_unlocked=True),
                          _locking=False, note_editor_view=AsyncMock())
    await TrebnicApp._lock_now(app)
    assert not app._root.visible and not app.drawer.open and not app.snack.snack.open
    app.note_editor_view.flush_draft.assert_awaited_once()
    app.auth_ctrl.lock.assert_called_once()
    app.auth_ctrl.show_unlock_dialog.assert_called_once_with(allow_cancel=False)


async def test_avatar_survives_picker_cache_cleanup(tmp_path, monkeypatch):
    from models.entities import AppState
    from ui.pages.profile_view import ProfilePage

    monkeypatch.setattr("database.DB_PATH", tmp_path / "test.db")
    image = tmp_path / "temporary.png"
    image.write_bytes(b"selected")
    page = Mock(services=[])

    def profile():
        return ProfilePage(page, AppState(), Mock(), Mock(), Mock(), Mock())

    first = profile()
    first._file_picker = Mock(pick_files=AsyncMock(return_value=[SimpleNamespace(path=str(image))]))
    first._on_avatar_click(None)
    await page.run_task.call_args.args[0]()
    image.unlink()
    assert profile()._avatar == b"selected"


def test_repeated_undo_uses_fresh_snackbar():
    from ui.helpers import SnackService

    page = Mock(overlay=[])
    service = SnackService(page)
    first, second = Mock(), Mock()
    service.show("Deleted", action_label="Undo", on_action=first)
    old = service.snack
    old.open = False
    service.show("Deleted", action_label="Undo", on_action=second)
    assert page.overlay == [service.snack]
    assert service.snack is not old and old.on_action is None
    service.snack.on_action(None)
    second.assert_called_once_with()
    first.assert_not_called()
