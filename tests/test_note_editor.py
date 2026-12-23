import asyncio
from contextlib import asynccontextmanager
from datetime import date, timedelta
from functools import partial
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import flet as ft
import pytest

from app import TrebnicApp
from config import NavItem, PageType
from database import DatabaseError, db
from services.daily_notes_service import DailyNoteService
from ui.navigation import NavigationManager
from ui.pages import CalendarView, NoteEditorView, NotesView


@pytest.fixture
def app(services):
    page = Mock()
    pending = []
    page.run_task.side_effect = lambda fn, *args: pending.append(partial(fn, *args))
    state = services.state
    state.selected_nav = NavItem.NOTES
    nav = NavigationManager(page, state)
    notes = DailyNoteService()
    editor = NoteEditorView(page, state, notes, Mock(), nav.navigate_to)
    app = SimpleNamespace(page=page, state=state, nav_manager=nav, page_content=ft.Container(),
                          notes_view=Mock(), profile_page=Mock(), note_editor_view=editor, tasks_view=Mock(),
                          notes=notes, pending=pending, service=services.task)
    app.notes_view.build.return_value = ft.Column()
    app.profile_page.build.return_value = ft.Column()
    nav._on_content_update = partial(TrebnicApp.update_content, app)
    return app


async def drain(app):
    while app.pending:
        await app.pending.pop(0)()


async def open_note(app, day):
    app.state.editing_note_date = day
    app.nav_manager.navigate_to(PageType.NOTE_EDITOR)
    await drain(app)
    return app.note_editor_view._note_field


@pytest.mark.parametrize("count", [0, 49, 50, 51, 101])
async def test_archive_pages_expose_every_note_once(app, count):
    today = date.today()
    await app.notes.save_note(today, "Today")
    await app.notes.save_note(today - timedelta(days=count + 2), "   ")
    dates = [today - timedelta(days=i) for i in range(1, count + 1)]
    for day in dates:
        await app.notes.save_note(day, day.isoformat())
    view = NotesView(app.page, app.state, app.notes, Mock(), app.nav_manager.navigate_to)
    view.build()
    await view._refresh_async()
    expected_count = min(count, 50)
    assert len(view._recent_list.controls) == expected_count
    for _ in range((max(count - 1, 0)) // 50):
        assert view._older_button.visible
        await view._older_button.on_click(None)
        expected_count = min(count, expected_count + 50)
        assert len(view._recent_list.controls) == expected_count
    assert not view._older_button.visible
    assert [note.date for note in view._recent_notes] == dates
    if count > 50:
        card = view._recent_list.controls[-1]
        card.on_click(None)
        view._recent_list.controls[-1].content.controls[-1].controls[-1].on_click(None)
        await drain(app)
        field = app.note_editor_view._note_field
        assert field.value == dates[-1].isoformat()
        field.value = "Edited from history"
        app.page_content.content.controls[0].controls[0].on_click(None)
        await drain(app)
        assert (await app.notes.get_note(dates[-1])).content == "Edited from history"
        assert (await app.notes.get_note(today)).content == "Today"


async def test_calendar_edits_and_deletes_selected_historical_note(app):
    today = date.today()
    day = today - timedelta(days=70)
    await app.notes.save_note(day, "Historical note")
    await app.notes.save_note(today, "Today")
    app.state.selected_nav = NavItem.CALENDAR
    app.state.calendar_offset = -10
    notes = NotesView(app.page, app.state, app.notes, Mock(), app.nav_manager.navigate_to)
    calendar = CalendarView(app.page, app.state, app.notes, Mock(), on_open_notes=notes.open_editor)
    app._refresh_state_and_build_calendar = AsyncMock()
    await calendar._load_note_dates(day, day)

    async def open_from_calendar():
        calendar._create_day_column(day, today).content.controls[0].on_click(None)
        await drain(app)
        preview = app.page.show_dialog.call_args.args[0]
        preview.actions[-1].on_click(None)
        await drain(app)
        assert app.note_editor_view.note_date == day
        return app.note_editor_view._note_field

    field = await open_from_calendar()
    assert field.value == "Historical note"
    field.value = "Edited in Calendar"
    app.page_content.content.controls[0].controls[0].on_click(None)
    await drain(app)
    assert app.state.current_page is PageType.TASKS
    assert (await open_from_calendar()).value == "Edited in Calendar"
    app.page_content.content.controls[0].controls[-1].on_click(None)
    app.page.show_dialog.call_args.args[0].actions[-1].on_click(None)
    await drain(app)
    assert app.state.selected_nav is NavItem.CALENDAR and app.state.calendar_offset == -10
    assert app.state.current_page is PageType.TASKS
    assert await app.notes.get_note(day) is None
    assert (await app.notes.get_note(today)).content == "Today"


async def test_history_retry_and_newer_insert_keep_paging_stable(app, monkeypatch):
    monkeypatch.setattr("ui.pages.notes_view.HISTORY_PAGE_SIZE", 2)
    today = date.today()
    dates = [today - timedelta(days=i) for i in (2, 4, 6, 8)]
    for day in dates:
        await app.notes.save_note(day, day.isoformat())
    view = NotesView(app.page, app.state, app.notes, Mock(), app.nav_manager.navigate_to)
    await view._refresh_async()
    assert [n.date for n in view._recent_notes] == dates[:2]
    with monkeypatch.context() as patch:
        patch.setattr(app.notes, "get_recent_notes", AsyncMock(side_effect=DatabaseError("busy")))
        await view._older_button.on_click(None)
    assert view._older_button.visible and not view._older_button.disabled
    assert [n.date for n in view._recent_notes] == dates[:2]
    newer = today - timedelta(days=1)
    await app.notes.save_note(newer, "Newer")
    await view._older_button.on_click(None)
    assert [n.date for n in view._recent_notes] == dates
    await view._refresh_async()
    assert [n.date for n in view._recent_notes] == [newer, *dates[:3]]
    await view._older_button.on_click(None)
    assert [n.date for n in view._recent_notes] == [newer, *dates]
    assert not view._older_button.visible


@pytest.fixture
def voice_editor(app, monkeypatch, connect_voice):
    editor = app.note_editor_view
    connect_voice(editor)
    monkeypatch.setattr("ui.pages.note_editor_view.load_api_key", AsyncMock(return_value="test"))
    monkeypatch.setattr(ft.TextField, "update", lambda self: None)
    monkeypatch.setattr(ft.IconButton, "update", lambda self: None)
    return editor


async def test_note_save_starts_before_speech_cancellation_returns(app, voice_editor):
    import asyncio

    await app.notes.save_note(date.today(), "Original")
    await open_note(app, date.today())
    await voice_editor._on_mic_tap()
    voice_editor._note_field.value = "Edited"
    saved, release = asyncio.Event(), asyncio.Event()
    persist = voice_editor._save_draft

    async def record(*args, **kwargs):
        result = await persist(*args, **kwargs)
        saved.set()
        return result

    voice_editor.voice.service.cancel = release.wait
    voice_editor._save_draft = record
    finishing = asyncio.create_task(voice_editor.finish_editing())
    try:
        await asyncio.wait_for(saved.wait(), 1)
    finally:
        release.set()
        await finishing


async def test_missing_voice_completion_releases_button(app, voice_editor):
    await open_note(app, date.today())
    voice = voice_editor.voice
    await voice_editor._on_mic_tap()
    button = voice.button
    await voice_editor._on_mic_tap()
    await asyncio.sleep(3.7)
    assert voice.field is None and button.icon == ft.Icons.MIC
    await voice_editor._on_mic_tap()
    assert voice.field is voice_editor._refine_field
    await voice.cancel()


async def test_note_dictation_preserves_instruction_across_sessions(app, voice_editor, monkeypatch):
    editor = voice_editor
    day = date.today()
    await app.notes.save_note(day, "Original")
    await open_note(app, day)
    editor._refine_field.value = "Păstrează ideea\n"
    await editor._on_mic_tap()
    editor.emit("și")
    editor.emit("și scurtează")
    await editor._on_mic_tap()
    editor.voice.service.stop.assert_awaited_once()
    editor.voice.service.on_status(SimpleNamespace(data='{"status":"notListening"}'))
    editor.emit("și scurtează fraza", final=True)
    await editor._on_mic_tap()
    editor.emit(".", final=True)
    expected = "Păstrează ideea\nși scurtează fraza."
    assert editor._refine_field.value == expected

    refine = AsyncMock(return_value="Reformulare")
    monkeypatch.setattr("ui.pages.note_editor_view.refine_note", refine)
    await editor._refine_async()
    refine.assert_awaited_once_with("Original", expected)
    assert (await app.notes.get_note(day)).content == "Original"
    preview = app.page.show_dialog.call_args.args[0]
    preview.open = True
    await preview.actions[-1].on_click(None)
    editor.emit("întârziat", final=True)
    assert editor._refine_field.value == ""
    assert (await app.notes.get_note(day)).content == "Reformulare"
    editor.snack.show.call_args.kwargs["on_action"]()
    await drain(app)
    assert (await app.notes.get_note(day)).content == "Original"


async def test_late_dictation_preserves_manual_edit_and_next_note(app, voice_editor):
    editor = voice_editor
    await open_note(app, date.today())
    editor._refine_field.value = "Scris"
    await editor._on_mic_tap()
    editor.emit("dictat")
    editor._refine_field.value = "Corectat manual"
    editor.emit("revizuit", final=True)
    assert editor._refine_field.value == "Corectat manual"
    await editor._on_mic_tap()
    await open_note(app, date.today() - timedelta(days=1))
    editor._refine_field.value = "Altă notiță"
    editor.emit("din sesiunea anterioară", final=True)
    assert editor._refine_field.value == "Altă notiță"


async def test_refine_preserves_instruction_typed_while_waiting(app, voice_editor, monkeypatch):
    editor = voice_editor
    ready, finish = asyncio.Event(), asyncio.Event()

    async def refine(content, instruction):
        assert instruction == "Adaugă detalii"
        ready.set()
        await finish.wait()
        return "Reformulare"

    await app.notes.save_note(date.today(), "Original")
    await open_note(app, date.today())
    editor._refine_field.value = "Adaugă"
    await editor._on_mic_tap()
    editor.emit("detalii")
    monkeypatch.setattr("ui.pages.note_editor_view.refine_note", refine)
    sending = asyncio.create_task(editor._refine_async())
    try:
        await asyncio.wait_for(ready.wait(), 2)
        editor._refine_field.value = "Următoarea instrucțiune"
        editor.emit("rezultat întârziat", final=True)
    finally:
        finish.set()
        await sending
    assert editor._refine_field.value == "Următoarea instrucțiune"


async def test_refine_preserves_changes_during_mic_cancellation(app, voice_editor, monkeypatch):
    editor = voice_editor
    await app.notes.save_note(date.today(), "Original")
    await open_note(app, date.today())
    await editor._on_mic_tap()
    editor.emit("Prima instrucțiune")
    cancel = editor.voice.service.cancel

    async def cancel_and_type():
        await cancel()
        editor._refine_field.value = "Text nou"

    editor.voice.service.cancel = cancel_and_type
    refine = AsyncMock(return_value="Modificat")
    monkeypatch.setattr("ui.pages.note_editor_view.refine_note", refine)
    await editor._refine_async()
    refine.assert_awaited_once_with("Original", "Prima instrucțiune")
    assert editor._refine_field.value == "Text nou"


async def test_deleting_edited_past_note_preserves_today(app):
    today = date.today()
    past = today - timedelta(days=1)
    await app.notes.save_note(today, "Today")
    await app.notes.save_note(past, "Yesterday")
    field = await open_note(app, past)
    field.value = "Edited yesterday"
    app.page_content.content.controls[0].controls[-1].on_click(None)
    dialog = app.page.show_dialog.call_args.args[0]
    dialog.actions[-1].on_click(None)
    await drain(app)
    assert app.state.current_page is PageType.NOTES
    assert await app.notes.get_note(past) is None
    assert (await app.notes.get_note(today)).content == "Today"


async def test_profile_keeps_last_edit_during_loading(app, monkeypatch):
    day = date.today()
    field = await open_note(app, day)
    field.value = "First"

    async def load():
        field.value = "Last"
        await field.on_change(SimpleNamespace(control=field))

    monkeypatch.setattr(app.service, "ensure_history", load)
    TrebnicApp._on_profile_click(app, None)
    await drain(app)
    assert app.state.current_page is PageType.PROFILE
    assert (await app.notes.get_note(day)).content == "Last"


@pytest.mark.parametrize("destination", [PageType.NOTES, PageType.PROFILE])
async def test_failed_save_keeps_editor_and_retry_writes_original_date(app, monkeypatch, destination):
    today = date.today()
    past = today - timedelta(days=2)
    await app.notes.save_note(past, "Original")
    field = await open_note(app, past)
    field.value = "Changed"
    with monkeypatch.context() as m:
        m.setattr(app.notes, "save_note", AsyncMock(side_effect=DatabaseError("full")))
        if destination is PageType.NOTES:
            app.page_content.content.controls[0].controls[0].on_click(None)
        else:
            app.nav_manager.navigate_to(destination)
        await drain(app)
    assert app.state.current_page is PageType.NOTE_EDITOR
    assert app.state.editing_note_date == past
    assert app.note_editor_view._note_field is field
    assert field.value == "Changed"
    assert (await app.notes.get_note(past)).content == "Original"
    app.nav_manager.navigate_to(destination)
    await drain(app)
    assert app.state.current_page is destination
    assert (await app.notes.get_note(past)).content == "Changed"
    assert await app.notes.get_note(today) is None


async def test_switching_note_writes_draft_to_its_own_date(app):
    today = date.today()
    past = today - timedelta(days=3)
    await app.notes.save_note(today, "Today")
    field = await open_note(app, past)
    field.value = "Earlier day"
    current_field = await open_note(app, today)
    assert (await app.notes.get_note(past)).content == "Earlier day"
    assert current_field.value == "Today"


async def test_navigation_during_delete_cannot_recreate_the_note(app, monkeypatch):
    past = date.today() - timedelta(days=1)
    await app.notes.save_note(past, "Original")
    field = await open_note(app, past)
    field.value = "Unsaved change"
    delete_note = app.notes.delete_note
    started = asyncio.Event()
    release = asyncio.Event()

    async def delayed(day, **kwargs):
        started.set()
        await release.wait()
        await delete_note(day, **kwargs)

    monkeypatch.setattr(app.notes, "delete_note", delayed)
    app.note_editor_view._confirm_delete(past)
    app.page.show_dialog.call_args.args[0].actions[-1].on_click(None)
    deleting = asyncio.create_task(app.pending.pop(0)())
    await started.wait()
    app.nav_manager.navigate_to(PageType.NOTES)
    leaving = asyncio.create_task(drain(app))
    await asyncio.sleep(0)
    release.set()
    await asyncio.gather(deleting, leaving)
    await drain(app)
    assert await app.notes.get_note(past) is None
    assert await app.notes.get_note(date.today()) is None


async def test_late_load_cannot_overwrite_next_editor(app, monkeypatch):
    today = date.today()
    past = today - timedelta(days=4)
    await app.notes.save_note(today, "Today")
    await app.notes.save_note(past, "Earlier")
    get_note = app.notes.get_note
    started = asyncio.Event()
    release = asyncio.Event()

    async def delayed(day):
        if day == past:
            started.set()
            await release.wait()
        return await get_note(day)

    monkeypatch.setattr(app.notes, "get_note", delayed)
    opening = asyncio.create_task(open_note(app, past))
    await started.wait()
    assert app.note_editor_view._note_field.read_only
    current = await open_note(app, today)
    current.value = "Today's draft"
    release.set()
    await opening
    assert current.value == "Today's draft"
    app.nav_manager.navigate_to(PageType.NOTES)
    await drain(app)
    assert (await get_note(today)).content == "Today's draft"
    assert (await get_note(past)).content == "Earlier"


async def test_typing_persists_last_change_during_slow_autosave(app, monkeypatch):
    day = date.today()
    field = await open_note(app, day)
    started, release = asyncio.Event(), asyncio.Event()
    save = app.notes.save_note

    async def delayed(day, text, **kwargs):
        started.set()
        await release.wait()
        await save(day, text, **kwargs)

    monkeypatch.setattr(app.notes, "save_note", delayed)
    field.value = "First"
    saving = asyncio.create_task(field.on_change(SimpleNamespace(control=field)))
    await started.wait()
    field.value = "  Latest line\n"
    release.set()
    await saving
    assert (await app.notes.get_note(day)).content == "  Latest line\n"


@pytest.mark.parametrize("event", ["INACTIVE", "HIDE", "PAUSE", "DETACH", "disconnect"])
async def test_background_flush_keeps_editor_writable(app, event):
    day = date.today()
    field = await open_note(app, day)
    field.value = "Before suspension"
    if event == "disconnect":
        await TrebnicApp._on_disconnect(app, None)
    else:
        await TrebnicApp._on_app_lifecycle_state_change(app, SimpleNamespace(state=ft.AppLifecycleState[event]))
    assert (await app.notes.get_note(day)).content == field.value
    assert field is app.note_editor_view._note_field and not field.read_only
    field.value = "After returning"
    await field.on_change(SimpleNamespace(control=field))
    assert (await app.notes.get_note(day)).content == field.value


async def test_window_close_waits_for_current_draft_and_stays_open_on_failure(app, monkeypatch):
    day = date.today()
    field = await open_note(app, day)
    field.value = "Before close"
    app.page.window.destroy = AsyncMock()
    close = SimpleNamespace(type=ft.WindowEventType.CLOSE)
    with monkeypatch.context() as patch:
        patch.setattr(app.notes, "save_note", AsyncMock(side_effect=DatabaseError("full")))
        await TrebnicApp._on_window_event(app, close)
    app.page.window.destroy.assert_not_awaited()
    assert field is app.note_editor_view._note_field
    await TrebnicApp._on_window_event(app, close)
    assert (await app.notes.get_note(day)).content == field.value
    app.page.window.destroy.assert_awaited_once()


async def test_expired_session_saves_before_database_close(app, monkeypatch):
    day = date.today()
    field = await open_note(app, day)
    field.value = "Final edit"
    app.page.run_task.side_effect = RuntimeError("Session disconnected")
    app._unsubscribe_all = Mock()
    app.task_handler = app.timer_ctrl = app.stats_page = None
    app.chatgpt_bridge = app.timer_svc = AsyncMock()
    app._cleanup = partial(TrebnicApp._cleanup, app)
    monkeypatch.setattr("app._pending_cleanup", None)
    monkeypatch.setattr("app.notification_service.cleanup", AsyncMock())

    async def close():
        assert (await app.notes.get_note(day)).content == "Final edit"

    close_db = AsyncMock(side_effect=close)
    monkeypatch.setattr(db, "close", close_db)
    await TrebnicApp._on_page_close(app, None)
    close_db.assert_awaited_once()


async def test_old_field_events_cannot_overwrite_import_or_reopened_note(app):
    day = date.today()
    field = await open_note(app, day)
    field.value = "Old draft"
    app._translate_controls = app.rebuild_sidebar = Mock()
    TrebnicApp._on_data_reset(app, None)
    await app.notes.save_note(day, "Imported")
    current = await open_note(app, day)
    await field.on_change(SimpleNamespace(control=field))
    assert current.value == (await app.notes.get_note(day)).content == "Imported"


async def test_late_autosave_cannot_recreate_deleted_note(app):
    day = date.today() - timedelta(days=1)
    field = await open_note(app, day)
    field.value = "Last edit"
    await field.on_change(SimpleNamespace(control=field))
    app.note_editor_view._confirm_delete(day)
    app.page.show_dialog.call_args.args[0].actions[-1].on_click(None)
    await drain(app)
    await field.on_change(SimpleNamespace(control=field))
    assert await app.notes.get_note(day) is None


@pytest.mark.parametrize("restore", [False, True])
@pytest.mark.parametrize("delete", [False, True])
async def test_note_write_queued_behind_data_replacement(app, monkeypatch, restore, delete):
    day = date.today() - timedelta(days=1)
    await app.notes.save_note(day, "Original")
    field = await open_note(app, day)
    field.value = "Old draft"
    started, release, waiting = asyncio.Event(), asyncio.Event(), asyncio.Event()
    transaction = db._transaction
    connection = db._get_connection

    @asynccontextmanager
    async def hold_replacement(**kwargs):
        async with transaction(**kwargs) as conn:
            started.set()
            await release.wait()
            yield conn

    @asynccontextmanager
    async def observe_write():
        if asyncio.current_task() is writing:
            waiting.set()
        async with connection() as conn:
            yield conn

    monkeypatch.setattr(db, "_transaction", hold_replacement)
    if restore:
        replacement = db.import_all([], [], [], [{"date": day.isoformat(), "content": "Imported"}], {})
    else:
        replacement = db.clear_all()
    replacing = asyncio.create_task(replacement)
    await asyncio.wait_for(started.wait(), 2)
    monkeypatch.setattr(db, "_get_connection", observe_write)
    if delete:
        app.note_editor_view._confirm_delete(day)
        app.page.show_dialog.call_args.args[0].actions[-1].on_click(None)
        writing = asyncio.create_task(drain(app))
    else:
        writing = asyncio.create_task(field.on_change(SimpleNamespace(control=field)))
    try:
        await asyncio.wait_for(waiting.wait(), 2)
    finally:
        release.set()
    await asyncio.gather(replacing, writing)
    note = await app.notes.get_note(day)
    assert (note.content if note else None) == ("Imported" if restore else None)


async def test_offline_refine_preserves_note_and_reports_error(app, voice_editor, monkeypatch):
    import httpx
    from i18n import t
    await app.notes.save_note(date.today(), "Original")
    await open_note(app, date.today())
    voice_editor._refine_field.value = "Shorter"
    monkeypatch.setattr("ui.pages.note_editor_view.refine_note", AsyncMock(side_effect=httpx.ConnectError("offline")))
    await voice_editor._refine_async()
    assert voice_editor.snack.show.call_args.args[0] == t("error_connection")
    assert (await app.notes.get_note(date.today())).content == "Original"


async def test_undo_does_not_overwrite_newer_note(app, voice_editor, monkeypatch):
    await app.notes.save_note(date.today(), "Original")
    field = await open_note(app, date.today())
    voice_editor._refine_field.value = "Shorter"
    monkeypatch.setattr("ui.pages.note_editor_view.refine_note", AsyncMock(return_value="New"))
    await voice_editor._refine_async()
    preview = app.page.show_dialog.call_args.args[0]
    preview.open = True
    await preview.actions[-1].on_click(None)
    field.value = "Updated"
    await voice_editor.flush_draft()
    voice_editor.snack.show.call_args.kwargs["on_action"]()
    await drain(app)
    assert (await app.notes.get_note(date.today())).content == "Updated"


async def test_undo_note_deletion_restores_draft(app):
    day = date.today() - timedelta(days=1)
    await app.notes.save_note(day, "Original")
    field = await open_note(app, day)
    field.value = "Latest"
    app.note_editor_view._confirm_delete(day)
    app.page.show_dialog.call_args.args[0].actions[-1].on_click(None)
    await drain(app)
    app.note_editor_view.snack.show.call_args.kwargs["on_action"]()
    await drain(app)
    assert (await app.notes.get_note(day)).content == "Latest"
