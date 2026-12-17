import asyncio
from datetime import datetime
from models.entities import Task
from services.state_manager import StateManager
from concurrent.futures import Future
from unittest.mock import Mock, AsyncMock

from database import db
from services.logic import TaskService
from ui.app_initializer import AppInitializer


async def test_database_close_waits_for_existing_query(services):
    async with db._get_connection() as conn:
        closing = asyncio.create_task(db.close())
        await asyncio.sleep(0)
        assert not closing.done()
        async with conn.execute("SELECT 1") as cursor:
            assert (await cursor.fetchone())[0] == 1
    await closing
    assert db._conn is None
    async with db._get_connection() as conn:
        async with conn.execute("SELECT 2") as cursor:
            assert (await cursor.fetchone())[0] == 2


async def test_initialization_loads_on_current_loop(services, monkeypatch):
    loop = asyncio.get_running_loop()
    original = TaskService.load_state_async
    async def load(*, include_tasks):
        assert asyncio.get_running_loop() is loop
        assert not include_tasks
        return await original(include_tasks=include_tasks)
    monkeypatch.setattr(TaskService, "load_state_async", load)
    monkeypatch.setattr(TaskService, "load_state", Mock(side_effect=AssertionError("secondary loop")))
    initializer = AppInitializer(Mock())
    await initializer._init_services()
    assert initializer.components.pending_error is None
    assert initializer.components.state.projects


async def test_reopen_waits_for_old_page_cleanup(monkeypatch):
    import app
    cleanup = Future()
    monkeypatch.setattr(app, "_pending_cleanup", cleanup)
    initializer = Mock()
    initializer.initialize = AsyncMock(return_value="components")
    monkeypatch.setattr(app, "AppInitializer", Mock(return_value=initializer))
    constructor = Mock()
    constructor.return_value._init_auth = AsyncMock()
    initializer.start_notifications.side_effect = lambda: constructor.return_value._init_auth.assert_awaited_once()
    monkeypatch.setattr(app, "TrebnicApp", constructor)
    page = Mock()
    opening = asyncio.create_task(app.create_app(page))
    await asyncio.sleep(0)
    initializer.initialize.assert_not_awaited()
    cleanup.set_result(None)
    await opening
    initializer.initialize.assert_awaited_once()
    constructor.assert_called_once_with(page, "components")
    initializer.start_notifications.assert_called_once()


async def test_deferred_start_recovers_one_task_then_loads_history_on_demand(services, monkeypatch):
    running = await db.save_task(Task("Active", 0, 0, None, None).to_dict())
    done = await db.save_task(Task("Past", 0, 0, None, None).to_dict(is_done=True))
    await db.save_time_entry(dict(task_id=running, start_time=datetime.now().isoformat(), end_time=None))
    load = AsyncMock(wraps=db.load_tasks)
    monkeypatch.setattr(db, "load_tasks", load)
    state = await TaskService.load_state_async(include_tasks=False)
    service = TaskService(state, state_manager=StateManager(state))
    assert state.recovered_timer_entry.task_id == running
    assert [task.id for task in state.tasks] == [running]
    assert not state.done_tasks and not state.history_loaded
    assert await service.load_task(done, pending_only=True) is None
    load.assert_not_awaited()
    await service.ensure_history()
    await service.ensure_history()
    load.assert_awaited_once()
    assert state.history_loaded and state.get_task_by_id(done).title == "Past"
