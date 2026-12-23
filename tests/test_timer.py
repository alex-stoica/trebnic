import asyncio
import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
import pytest_asyncio

from api import TrebnicAPI
from app import TrebnicApp
from config import NavItem, PageType
from database import DatabaseError, db
from events import AppEvent, event_bus
from models.entities import AppState, Task, TimeEntry
from services.notification_service import NotificationService
from services.timer import TimerService
from ui.app_initializer import AppInitializer
from ui.helpers import SnackService
from ui.pages.task_view import TasksView
from ui.timer_controller import TimerController


def task(id=1):
    return Task(f"Timer {id}", 0, 900, None, None, id=id)


class Clock(datetime):
    value = datetime.now() - timedelta(hours=2)

    @classmethod
    def now(cls):
        return cls.value


class Store:
    def __init__(self):
        self.rows = {}
        self.next_id = 1
        self.save_entered = asyncio.Event()
        self.save_release = asyncio.Event()
        self.save_release.set()
        self.finish_entered = asyncio.Event()
        self.finish_release = asyncio.Event()
        self.finish_release.set()
        self.fail_save = False
        self.fail_finish = False
        self.fail_heartbeat = False

    async def save_time_entry(self, entry):
        self.save_entered.set()
        await self.save_release.wait()
        if self.fail_save or (entry.id is not None and self.fail_heartbeat):
            raise DatabaseError("write failed")
        id = entry.id
        if id is None:
            id = self.next_id
            self.next_id += 1
        self.rows[id] = dict(entry.to_dict(), id=id)
        return id

    async def save_entry_with_recompute(self, entry):
        self.finish_entered.set()
        await self.finish_release.wait()
        if self.fail_finish:
            raise DatabaseError("finalize failed")
        self.rows[entry.id] = entry.to_dict()
        total = sum(int((datetime.fromisoformat(r["end_time"]) - datetime.fromisoformat(r["start_time"])).total_seconds())
                    for r in self.rows.values() if r["task_id"] == entry.task_id and r["end_time"])
        return entry.id, {entry.task_id: total}

    async def delete_time_entry(self, id):
        self.finish_entered.set()
        await self.finish_release.wait()
        self.rows.pop(id, None)

    async def delete_entry_with_recompute(self, id):
        await self.delete_time_entry(id)
        return {}

    async def load_orphaned_running(self, keep_id=None):
        return [dict(r) for id, r in self.rows.items() if id != keep_id and not r["end_time"]]


async def settle():
    for _ in range(30):
        await asyncio.sleep(0)


@pytest_asyncio.fixture
async def timer_env(monkeypatch):
    Clock.value = datetime.now() - timedelta(hours=2)
    monkeypatch.setattr("services.timer.datetime", Clock)
    monkeypatch.setattr("services.timer.clock.seconds", lambda: Clock.value.timestamp())
    event_bus.clear()
    store, cache, timer = Store(), Mock(), TimerService()
    jobs, events = [], []
    def schedule(fn):
        job = asyncio.create_task(fn())
        jobs.append(job)
        return job
    timer.inject_dependencies(store, cache, schedule)
    subs = [event_bus.subscribe(ev, lambda data, ev=ev: events.append((ev, data)))
            for ev in (AppEvent.TIMER_STARTED, AppEvent.TIMER_STOPPING, AppEvent.TIMER_STOPPED,
                       AppEvent.TIMER_TICK, AppEvent.TIMER_FAILED)]
    yield timer, store, cache, jobs, events
    store.save_release.set()
    store.finish_release.set()
    timer.cleanup()
    await asyncio.wait_for(timer.wait_closed(), 3)
    for job in jobs:
        assert job.done() and not job.cancelled()
        assert job.exception() is None
    for sub in subs:
        sub.unsubscribe()
    event_bus.clear()


async def test_stop_before_initialization(timer_env):
    timer, store, _, _, events = timer_env
    timer.start(task())
    timer.stop()
    await timer.wait_closed()
    assert not store.rows
    assert not timer.running
    assert sum(ev == AppEvent.TIMER_STOPPED for ev, _ in events) == 1


async def test_stop_while_insert_pending(timer_env):
    timer, store, _, _, _ = timer_env
    store.save_release.clear()
    timer.start(task())
    await store.save_entered.wait()
    timer.stop()
    store.save_release.set()
    await timer.wait_closed()
    assert not store.rows


async def test_restart_while_insert_pending_keeps_ids_separate(timer_env):
    timer, store, _, _, _ = timer_env
    store.save_release.clear()
    timer.start(task())
    await store.save_entered.wait()
    old_entry = timer.current_entry
    timer.stop()
    timer.start(task(2))
    new_entry = timer.current_entry
    store.save_release.set()
    await settle()
    assert old_entry.id != new_entry.id
    assert set(store.rows) == {new_entry.id}
    assert store.rows[new_entry.id]["task_id"] == 2


async def test_restart_has_only_one_ticking_loop(timer_env):
    timer, _, _, jobs, events = timer_env
    timer.start(task())
    await settle()
    timer.stop()
    timer.start(task(2))
    Clock.value += timedelta(seconds=1)
    await asyncio.sleep(1.1)
    ticks = [data for ev, data in events if ev == AppEvent.TIMER_TICK]
    assert ticks == [1]
    assert sum(not job.done() for job in jobs) == 1


async def test_timer_position_survives_database_reopen(services, tmp_path, monkeypatch):
    import database

    await db.close()
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "positions.db")
    db._initialized = False
    await db.init_db()

    monkeypatch.setattr(TrebnicApp, "_build_layout", Mock())

    async def open_timer():
        init = AppInitializer(Mock())
        components = init.components
        components.timer_svc = TimerService()
        components.settings_service = services.settings
        components.state = AppState()
        components.service, components.calendar_view, components.nav_manager = Mock(), Mock(), Mock()
        components.chatgpt_bridge = Mock()
        await init._init_timer_controller()
        app = TrebnicApp(init.page, components)
        app._unsubscribe_all()
        assert app.timer_widget is components.timer_widget is app.timer_ctrl.timer_widget
        return app.timer_ctrl

    first = await open_timer()
    try:
        movable = first.timer_widget.movable
        assert (movable.x, movable.y) == (152, 590)
        assert movable.on_move_cancel is None
        await movable.on_move_end(SimpleNamespace(data={"x": 20, "y": 42}))
        await movable.on_move_end(SimpleNamespace(data='{"x":0,"y":89.5}'))
        await movable.on_move_end(SimpleNamespace(data='{"x":10}'))
    finally:
        first.cleanup()
        await db.close()

    second = await open_timer()
    try:
        assert second.timer_widget is not first.timer_widget
        second.timer_widget.start("Restored")
        restored = second.timer_widget.movable
        assert (restored.x, restored.y) == (0, 89.5)
    finally:
        second.cleanup()


@pytest.mark.parametrize("value", [
    "invalid", [], {"x": -1, "y": 5}, {"x": True, "y": 3},
    {"x": 10, "y": float("inf")}, {"x": 0, "y": float("nan")},
])
async def test_invalid_timer_position_uses_defaults(value):
    ctrl = TimerController(Mock(), TimerService(), Mock())
    try:
        settings = AsyncMock()
        settings.get_setting.return_value = value
        await ctrl.bind_position(settings)
        surface = ctrl.timer_widget.movable
        assert (surface.x, surface.y) == (152, 590)
        await surface.on_move_end(SimpleNamespace(data=value))
        settings.set_setting.assert_not_awaited()
    finally:
        ctrl.cleanup()


async def test_position_storage_failure_does_not_disable_timer():
    settings = AsyncMock()
    settings.get_setting.side_effect = DatabaseError("read")
    settings.set_setting.side_effect = DatabaseError("write")
    ctrl = TimerController(Mock(), TimerService(), Mock())
    try:
        await ctrl.bind_position(settings)
        await ctrl.timer_widget.movable.on_move_end(SimpleNamespace(data={"x": 9, "y": 40}))
        settings.set_setting.assert_awaited_once()
        ctrl.timer_widget.start("Still usable")
        assert ctrl.timer_widget.visible
    finally:
        ctrl.cleanup()


@pytest.mark.parametrize("elapsed", [1, 120])
@pytest.mark.parametrize("nav", [NavItem.TODAY, NavItem.CALENDAR])
async def test_stop_hides_once_and_refreshes_once(timer_env, elapsed, nav, monkeypatch):
    timer, _, _, _, _ = timer_env
    app = TrebnicApp.__new__(TrebnicApp)
    app.state = AppState(selected_nav=nav, current_page=PageType.TASKS)
    app.service = Mock(refresh_state_tasks=AsyncMock(), get_filtered_tasks=AsyncMock(return_value=([], [])))
    app.service.get_calendar_tasks = AsyncMock(return_value={})
    app.page = Mock(overlay=[])
    app.page_content = Mock()
    app.calendar_view = Mock(get_visible_range=Mock(return_value=(None, None)), _load_note_dates=AsyncMock())
    snack = SnackService(app.page)
    app.tasks_view = TasksView(app.page, app.state, app.service, snack)
    app.tasks_view.build()
    pending = []
    app.page.run_task.side_effect = lambda fn: pending.append(fn)
    monkeypatch.setattr("ui.timer_controller.notification_service.show_immediate", AsyncMock())
    sub = event_bus.subscribe(AppEvent.REFRESH_UI, app._on_refresh_ui)
    ctrl = TimerController(app.page, timer, snack)
    widget = ctrl.timer_widget
    widget.update = Mock()
    try:
        assert timer.start(task())
        assert widget.visible
        widget.update.reset_mock()
        Clock.value += timedelta(seconds=elapsed)
        widget.stop_button.on_click(None)
        assert not widget.visible and not timer.running
        await timer.wait_closed()
        for fn in pending:
            await fn()
        widget.update.assert_called_once_with()
        assert snack.snack.open
        app.page.update.assert_called_once_with()
        if nav == NavItem.CALENDAR:
            app.service.refresh_state_tasks.assert_not_awaited()
            app.service.get_calendar_tasks.assert_awaited_once()
            app.calendar_view.build.assert_called_once_with({})
        else:
            app.service.refresh_state_tasks.assert_awaited_once()
            app.service.get_filtered_tasks.assert_awaited_once()
    finally:
        sub.unsubscribe()
        ctrl.cleanup()


async def test_delayed_stop_does_not_hide_new_timer(timer_env):
    timer, store, _, _, _ = timer_env
    widget, page, snack = Mock(), Mock(), Mock()
    ctrl = TimerController(page, timer, snack, widget)
    timer.start(task())
    await settle()
    store.finish_release.clear()
    timer.stop()
    await store.finish_entered.wait()
    assert widget.stop.call_count == 1
    timer.start(task(2))
    store.finish_release.set()
    await settle()
    assert timer.running and timer.active_task.id == 2
    assert widget.stop.call_count == 1
    ctrl.cleanup()


@pytest.mark.parametrize("seconds, saved", [(0, False), (0.9, False), (1, False), (20, False), (59, False), (59.9, False), (60, True), (60.9, True), (299.9, True), (300, True), (367, True)])
async def test_stop_threshold_and_exact_saved_duration(timer_env, seconds, saved):
    timer, store, cache, _, events = timer_env
    timer.start(task())
    await settle()
    Clock.value += timedelta(seconds=seconds)
    timer.sync_from_wall_clock()
    assert timer.seconds == int(seconds)
    timer.stop()
    await timer.wait_closed()
    assert bool(store.rows) == saved
    if saved:
        row = next(iter(store.rows.values()))
        duration = (datetime.fromisoformat(row["end_time"]) - datetime.fromisoformat(row["start_time"])).total_seconds()
        assert duration == int(seconds)
        cache.apply_spent.assert_called_with({1: int(seconds)})
        assert (AppEvent.TIMER_STOPPED, {"task": task(), "elapsed": int(seconds)}) in events
    else:
        assert (AppEvent.TIMER_STOPPED, None) in events
        cache.apply_spent.assert_not_called()


async def test_short_session_shows_explanation(timer_env):
    from i18n import t
    timer, _, _, _, _ = timer_env
    snack = Mock()
    controller = TimerController(Mock(), timer, snack, Mock())
    timer.start(task())
    await settle()
    Clock.value += timedelta(seconds=59)
    timer.stop()
    await timer.wait_closed()
    snack.show.assert_called_once_with(t("timer_discarded"), update=False)
    controller.cleanup()


async def test_initial_write_failure_clears_active_state(timer_env):
    timer, store, _, _, events = timer_env
    store.fail_save = True
    timer.start(task())
    await timer.wait_closed()
    assert not timer.running and timer.current_entry is None
    assert any(ev == AppEvent.TIMER_FAILED for ev, _ in events)
    assert not any(ev == AppEvent.TIMER_STOPPED for ev, _ in events)
    store.fail_save = False
    assert timer.start(task(2))


async def test_finalize_failure_is_not_reported_as_discard(timer_env):
    timer, store, _, _, events = timer_env
    timer.start(task())
    await settle()
    Clock.value += timedelta(seconds=360)
    store.fail_finish = True
    timer.stop()
    await timer.wait_closed()
    assert any(ev == AppEvent.TIMER_FAILED for ev, _ in events)
    assert not any(ev == AppEvent.TIMER_STOPPED for ev, _ in events)
    assert next(iter(store.rows.values()))["end_time"] is None


async def test_resume_updates_elapsed_and_heartbeat_without_busy_loop(timer_env):
    timer, store, _, _, events = timer_env
    timer.start(task())
    await settle()
    Clock.value += timedelta(seconds=125)
    timer.sync_from_wall_clock()
    await settle()
    assert timer.seconds == 125
    assert next(iter(store.rows.values()))["heartbeat_at"] == Clock.value.isoformat()
    count = len(events)
    await settle()
    assert len(events) == count


async def test_heartbeat_failure_retries_and_stop_still_saves(timer_env):
    timer, store, _, _, events = timer_env
    timer.start(task())
    await settle()
    store.fail_heartbeat = True
    Clock.value += timedelta(seconds=310)
    timer.sync_from_wall_clock()
    await settle()
    assert timer.running
    store.fail_heartbeat = False
    timer.sync_from_wall_clock()
    await settle()
    assert next(iter(store.rows.values()))["heartbeat_at"] is not None
    timer.stop()
    await timer.wait_closed()
    assert next(iter(store.rows.values()))["end_time"] is not None
    assert not any(ev == AppEvent.TIMER_FAILED for ev, _ in events)


async def test_stop_waits_for_inflight_heartbeat(timer_env):
    timer, store, _, _, _ = timer_env
    timer.start(task())
    await settle()
    store.save_entered.clear()
    store.save_release.clear()
    Clock.value += timedelta(seconds=310)
    timer.sync_from_wall_clock()
    await store.save_entered.wait()
    timer.stop()
    store.save_release.set()
    await timer.wait_closed()
    row = next(iter(store.rows.values()))
    assert row["end_time"] is not None and row["heartbeat_at"] is None


async def test_cleanup_drains_saved_session_and_prevents_restart(timer_env):
    timer, store, _, _, events = timer_env
    timer.start(task())
    await settle()
    Clock.value += timedelta(seconds=360)
    timer.cleanup()
    assert not timer.start(task(2))
    await timer.wait_closed()
    assert next(iter(store.rows.values()))["end_time"] is not None
    assert not any(ev == AppEvent.TIMER_STOPPED for ev, _ in events)


@pytest.mark.parametrize("banked", [0, 1, 20, 59, 60, 299, 360])
async def test_recovery_banks_only_heartbeat_and_reserves_start(timer_env, banked):
    timer, store, cache, _, _ = timer_env
    start = Clock.value - timedelta(hours=1)
    old = TimeEntry(task_id=1, start_time=start, heartbeat_at=start + timedelta(seconds=banked))
    old.id = await store.save_time_entry(old)
    assert timer.recover(old, task())
    assert not timer.start(task(2))
    assert not timer.recover(old, task())
    await settle()
    assert timer.seconds == 0
    assert timer.current_entry.id != old.id
    if banked >= 60:
        assert store.rows[old.id]["end_time"] == (start + timedelta(seconds=banked)).isoformat()
        cache.apply_spent.assert_called_with({1: banked})
    else:
        assert old.id not in store.rows


async def test_stop_during_recovery_does_not_restart(timer_env):
    timer, store, _, _, events = timer_env
    old = TimeEntry(task_id=1, start_time=Clock.value - timedelta(hours=1))
    old.id = await store.save_time_entry(old)
    store.finish_release.clear()
    timer.recover(old, task())
    await store.finish_entered.wait()
    timer.stop()
    store.finish_release.set()
    await timer.wait_closed()
    assert not timer.running and not store.rows
    assert sum(ev == AppEvent.TIMER_STARTED for ev, _ in events) == 1


async def test_orphan_reaping_never_removes_live_session(timer_env):
    timer, store, _, _, _ = timer_env
    timer.start(task())
    await settle()
    await timer.reap_orphaned_entries()
    assert set(store.rows) == {timer.current_entry.id}


async def test_unsaved_task_is_rejected(timer_env):
    timer, _, _, _, _ = timer_env
    with pytest.raises(ValueError):
        timer.start(task(None))
    assert not timer.running


async def test_real_database_tracks_and_recovers_canonical_totals(services, monkeypatch):
    Clock.value = datetime.now() - timedelta(hours=2)
    monkeypatch.setattr("services.timer.datetime", Clock)
    monkeypatch.setattr("services.timer.clock.seconds", lambda: Clock.value.timestamp())
    api = TrebnicAPI(services)
    item = await api.add_task("Timer database regression")
    timer = services.timer
    timer.inject_dependencies(services.time_entry, services.task, lambda fn: asyncio.create_task(fn()))
    timer.start(item)
    Clock.value += timedelta(seconds=361.8)
    timer.stop()
    await timer.wait_closed()
    entries = await services.time_entry.load_time_entries_for_task(item.id)
    assert len(entries) == 1 and not entries[0].is_running
    assert item.spent_seconds == 361
    old = TimeEntry(task_id=item.id, start_time=Clock.value - timedelta(seconds=600),
                    heartbeat_at=Clock.value - timedelta(seconds=280))
    old.id = await services.time_entry.save_time_entry(old)
    timer.recover(old, item)
    timer.stop()
    await timer.wait_closed()
    entries = await services.time_entry.load_time_entries_for_task(item.id)
    assert len(entries) == 2 and all(not e.is_running for e in entries)
    assert item.spent_seconds == 681
    timer.cleanup()


@pytest.fixture
def handle_notification(monkeypatch):
    monkeypatch.setattr(NotificationService, "_instance", None)
    svc = NotificationService()

    async def handle(action, task_id):
        task = Task.from_dict(await db.load_task_by_id(task_id))
        payload = json.loads(svc._encode_payload(task_id, svc._task_nudge_payload(task, datetime.now().date())))
        return await svc.handle_task_notification_action(action, task_id, db.data_generation, payload)

    return handle


@pytest.fixture
def notification_timer(services, monkeypatch):
    Clock.value = datetime.now() - timedelta(hours=1)
    monkeypatch.setattr("services.timer.datetime", Clock)
    monkeypatch.setattr("services.timer.clock.seconds", lambda: Clock.value.timestamp())
    timer = services.timer
    timer.inject_dependencies(services.time_entry, services.task, lambda fn: asyncio.create_task(fn()))
    return timer


@pytest.mark.parametrize("elapsed", [10, 180])
async def test_restore_drains_timer_before_reusing_entry_id(services, notification_timer, monkeypatch, elapsed):
    api = TrebnicAPI(services)
    timer = notification_timer
    old = await api.add_task("Original task")
    restoring, resume = asyncio.Event(), asyncio.Event()
    reconcile = db._reconcile_spent_seconds

    async def pause_import(conn):
        restoring.set()
        await resume.wait()
        await reconcile(conn)

    monkeypatch.setattr(db, "_reconcile_spent_seconds", pause_import)
    assert timer.start(old)
    Clock.value += timedelta(seconds=elapsed)
    backup = {
        "version": 1, "projects": [], "tasks": [{"id": 20, "title": "Restored task"}],
        "time_entries": [{"id": 1, "task_id": 20, "start_time": "2025-03-01T10:00:00",
                          "end_time": "2025-03-01T10:30:00"}],
    }
    job = asyncio.create_task(api.import_data(backup))
    try:
        await asyncio.wait_for(restoring.wait(), timeout=3)
        assert not timer.running
        assert not timer.start(old)
    finally:
        resume.set()
        await job
    restored = services.state.get_task_by_id(20)
    assert restored.spent_seconds == 1800
    assert timer.start(restored)
    timer.stop()
    await timer.wait_closed()
    entries = await api.get_time_entries(20)
    assert [(entry.id, entry.duration_seconds) for entry in entries] == [(1, 1800)]


async def test_invalid_backup_preserves_running_timer(services, notification_timer):
    api = TrebnicAPI(services)
    old = await api.add_task("Original task")
    timer = notification_timer
    assert timer.start(old)
    try:
        with pytest.raises((DatabaseError, ValueError)):
            await api.import_data({"version": 1, "projects": [],
                                   "tasks": [{"id": 20, "title": "Invalid date", "due_date": "2026-02-31"}]})
        assert timer.active_task is old
        assert (await db.load_task_by_id(old.id))["title"] == "Original task"
    finally:
        timer.stop()
        await timer.wait_closed()


@pytest.mark.parametrize("seconds", [20, 185])
async def test_notification_done_banks_matching_timer_once(services, notification_timer, handle_notification, seconds):
    task = await TrebnicAPI(services).add_task("Timed work")
    timer = notification_timer
    assert timer.start(task)
    Clock.value += timedelta(seconds=seconds)
    assert await handle_notification("task_done", task.id) == "done"
    assert await handle_notification("task_done", task.id) == "noop"
    row = await db.load_task_by_id(task.id)
    entries = await services.time_entry.load_time_entries_for_task(task.id)
    assert row["is_done"] and not timer.running
    assert all(not entry.is_running for entry in entries)
    assert len(entries) == int(seconds >= 60)
    assert row["spent_seconds"] == (seconds if seconds >= 60 else 0)


async def test_notification_done_keeps_other_timer_running(services, notification_timer, handle_notification):
    api = TrebnicAPI(services)
    first = await api.add_task("First")
    second = await api.add_task("Second")
    assert notification_timer.start(first)
    try:
        assert await handle_notification("task_done", second.id) == "done"
        assert notification_timer.running and notification_timer.active_task.id == first.id
    finally:
        notification_timer.stop()
        await notification_timer.wait_closed()


async def test_notification_done_retries_failed_timer_write(services, notification_timer, handle_notification, monkeypatch):
    task = await TrebnicAPI(services).add_task("Retry")
    assert notification_timer.start(task)
    Clock.value += timedelta(seconds=150)
    with monkeypatch.context() as patch:
        patch.setattr(services.time_entry, "save_entry_with_recompute", AsyncMock(side_effect=DatabaseError("busy")))
        with pytest.raises(DatabaseError, match="busy"):
            await handle_notification("task_done", task.id)
    assert not (await db.load_task_by_id(task.id))["is_done"]
    Clock.value += timedelta(seconds=100)
    assert await handle_notification("task_done", task.id) == "done"
    assert (await db.load_task_by_id(task.id))["spent_seconds"] == 150
    assert len(await services.time_entry.load_time_entries_for_task(task.id)) == 1


async def test_cannot_restart_timer_during_notification_completion(services, notification_timer, handle_notification, monkeypatch):
    task = await TrebnicAPI(services).add_task("Concurrent taps")
    before_save = asyncio.Event()
    resume_save = asyncio.Event()
    complete = db._finish_occurrence

    async def delayed_save(*args):
        before_save.set()
        await resume_save.wait()
        return await complete(*args)

    monkeypatch.setattr(db, "_finish_occurrence", delayed_save)
    job = asyncio.create_task(handle_notification("task_done", task.id))
    await asyncio.wait_for(before_save.wait(), 3)
    try:
        assert not notification_timer.start(task)
    finally:
        resume_save.set()
        await job
    assert not notification_timer.start(task)


async def test_old_notification_cannot_start_a_completed_task(services, monkeypatch):
    from types import SimpleNamespace
    from app import TrebnicApp

    api = TrebnicAPI(services)
    task = await api.add_task("Legacy completion")
    await api.complete_task(task)
    await services.task.set_task_completed_at(task, None)
    emit = Mock()
    monkeypatch.setattr(event_bus, "emit", emit)
    view = SimpleNamespace(page=Mock(), nav_manager=Mock(), service=services.task, state=services.state)
    await TrebnicApp._on_notification_tapped(view, {"action_id": "task_start", "task_id": task.id,
                                              "payload": {"data_generation": db.data_generation}})
    assert all(call.args[0] != AppEvent.TASK_START_TIMER_REQUESTED for call in emit.call_args_list)


async def test_recovery_banks_legacy_timer_on_completed_task(services, notification_timer):
    api = TrebnicAPI(services)
    task = await api.add_task("Finished before upgrade")
    await api.complete_task(task)
    entry = TimeEntry(task_id=task.id, start_time=Clock.value, heartbeat_at=Clock.value + timedelta(seconds=90))
    entry.id = await services.time_entry.save_time_entry(entry)
    services.state.recovered_timer_entry = entry
    page = Mock()
    controller = TimerController(page, notification_timer, Mock(), Mock())
    controller.recover_timer(services.state)
    await page.run_task.call_args.args[0]()
    assert not notification_timer.running
    assert (await db.load_task_by_id(task.id))["spent_seconds"] == 90
    controller.cleanup()


@pytest.mark.parametrize("kind", ["task", "project", "recurring"])
async def test_deletion_drains_pending_insert(services, kind):
    api = TrebnicAPI(services)
    item = await api.add_task("Delete timer regression")
    if kind == "project":
        from models.entities import Project
        project = Project("timer-test", "Timer test", "folder", "blue")
        await services.project.save_project(project)
        item.project_id = project.id
        await services.task.persist_task(item)
    if kind == "recurring":
        item.recurrent = True
        await services.task.persist_task(item)
    timer = services.timer
    timer.inject_dependencies(services.time_entry, services.task, lambda fn: asyncio.create_task(fn()))
    timer.start(item)
    if kind == "task":
        await services.task.delete_task(item)
    elif kind == "project":
        await services.project.delete_project(item.project_id)
    else:
        await services.task.delete_all_recurring_tasks(item)
    assert not timer.running
    assert not await services.time_entry.load_time_entries_for_task(item.id)
    assert not timer._jobs
    timer.cleanup()


async def test_threaded_scheduler_and_concurrent_start(timer_env):
    timer, store, cache, _, _ = timer_env
    loop = asyncio.get_running_loop()
    timer.inject_dependencies(store, cache, lambda fn: asyncio.run_coroutine_threadsafe(fn(), loop))
    results = await asyncio.gather(*(asyncio.to_thread(timer.start, task(id)) for id in range(1, 12)))
    assert sum(results) == 1
    Clock.value += timedelta(seconds=360)
    await asyncio.to_thread(timer.cleanup)
    await timer.wait_closed()
    assert len(store.rows) == 1
    assert next(iter(store.rows.values()))["end_time"] is not None


async def test_burst_of_stops_and_starts_has_no_orphans_or_duplicate_entries(timer_env):
    timer, store, cache, _, events = timer_env
    expected = 0
    for index in range(30):
        assert timer.start(task())
        seconds = 301 if index % 3 == 0 else 2
        Clock.value += timedelta(seconds=seconds)
        expected += seconds if seconds >= 60 else 0
        timer.stop()
        timer.stop()
        if index % 2:
            await asyncio.sleep(0)
    await timer.wait_closed()
    assert len(store.rows) == 10
    assert all(row["end_time"] is not None for row in store.rows.values())
    cache.apply_spent.assert_called_with({1: expected})
    assert sum(ev == AppEvent.TIMER_STOPPED for ev, _ in events) == 30
    assert not timer.running and not timer._sessions


@pytest.mark.parametrize("seconds", [15, 150])
@pytest.mark.parametrize("name", ["complete_task", "delete_task"])
async def test_remote_timer_rollback_and_retry(services, notification_timer, seconds, name):
    from services.remote_commands import RemoteCommands

    timer = notification_timer
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    item = await handler.api.add_task("Live")
    cmd = {"name": name, "id": "live", "arguments": {"task_id": item.id}}
    if name == "complete_task":
        cmd["arguments"]["duration_minutes"] = 1
    async with db._get_connection() as conn:
        await conn.execute("""CREATE TEMP TRIGGER fail_live BEFORE INSERT ON settings
            WHEN NEW.key='remote_command:live' BEGIN SELECT RAISE(ABORT,'busy'); END""")
    stopped = []
    event_bus.subscribe(AppEvent.TIMER_STOPPED, stopped.append)
    assert timer.start(item)
    entry = timer.current_entry
    try:
        Clock.value += timedelta(seconds=seconds)
        with pytest.raises(DatabaseError):
            await asyncio.wait_for(handler.execute(cmd), 3)
        assert timer.running and timer.current_entry is entry and not stopped
        assert not item.completed_at and item.spent_seconds == 0
        row, = await db.load_time_entries()
        assert row["id"] == entry.id and not row["end_time"]
        async with db._get_connection() as conn:
            await conn.execute("DROP TRIGGER fail_live")
        Clock.value += timedelta(seconds=5)
        result = await asyncio.wait_for(handler.execute(cmd), 3)
        assert result["status"] == "applied" and not timer.running
        assert await handler.execute(cmd) == result
        await asyncio.wait_for(timer.wait_closed(), 3)
        assert len(stopped) == 1
        if name == "complete_task":
            assert item.spent_seconds == (60 if seconds < 60 else seconds + 65)
            assert item.spent_seconds == (await db.load_task_by_id(item.id))["spent_seconds"]
            assert len(await db.load_time_entries()) == 1 + (seconds >= 60)
        else:
            assert not await db.load_time_entries() and await db.load_task_by_id(item.id) is None
    finally:
        timer.stop()
        await timer.wait_closed()


async def test_local_completion_rollback_keeps_timer(services, notification_timer, monkeypatch):
    item = await TrebnicAPI(services).add_task("Running")
    assert notification_timer.start(item)
    try:
        Clock.value += timedelta(seconds=120)
        with monkeypatch.context() as patch:
            patch.setattr(db, "_finish_occurrence", AsyncMock(side_effect=DatabaseError("busy")))
            with pytest.raises(DatabaseError):
                await services.task.complete_task(item)
        assert notification_timer.running and not item.spent_seconds
        Clock.value += timedelta(seconds=30)
        await services.task.complete_task(item)
        assert not notification_timer.running and item.spent_seconds == 150
    finally:
        notification_timer.stop()
        await notification_timer.wait_closed()


@pytest.mark.parametrize("shift", [-3600, 3600])
async def test_clock_change_does_not_change_tracked_time(timer_env, monkeypatch, shift):
    timer, store, cache, _, _ = timer_env
    elapsed = 0
    monkeypatch.setattr("services.timer.clock.seconds", lambda: elapsed)
    timer.start(task())
    await settle()
    Clock.value += timedelta(seconds=shift)
    elapsed = 125
    timer.sync_from_wall_clock()
    assert timer.seconds == 125
    timer.stop()
    await timer.wait_closed()
    cache.apply_spent.assert_called_with({1: 125})
