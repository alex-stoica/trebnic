"""Shared fixtures for Trebnic tests."""
import asyncio
from pathlib import Path

import pytest
import pytest_asyncio

import database as db_module
from core import ServiceContainer
from database import db
from events import event_bus
from registry import registry, Services
from services.logic import TaskService
from services.project_service import ProjectService
from services.settings_service import SettingsService
from services.state_manager import StateManager
from services.time_entry_service import TimeEntryService
from services.timer import TimerService


@pytest.fixture(scope="session")
def event_loop():
    """Use a single event loop for the whole test session.

    This avoids issues with aiosqlite connections being tied to one loop
    while pytest-asyncio creates a new loop per test by default.
    """
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture
async def services() -> ServiceContainer:
    """Provide a fresh ServiceContainer backed by an in-memory database.

    Reuses the module-level singletons (db, event_bus, registry) but
    resets their internal state between tests for isolation.
    """
    # Close any existing DB connection and force re-init
    await db.close()
    db._initialized = False
    db._conn_lock = None

    # Clear event subscriptions and service registrations
    event_bus.clear()
    registry.clear()

    # Point to a fresh in-memory database
    db_module.DB_PATH = Path(":memory:")

    # Register core services
    registry.register(Services.EVENT_BUS, event_bus)

    # Bootstrap: init schema, load state, create services
    state = await TaskService.load_state_async()

    state_manager = StateManager(state)
    task_service = TaskService(state, state_manager=state_manager)
    project_service = ProjectService(state)
    time_entry_service = TimeEntryService()
    settings_service = SettingsService(state)
    timer_service = TimerService()

    registry.register(Services.TASK, task_service)
    registry.register(Services.PROJECT, project_service)
    registry.register(Services.TIME_ENTRY, time_entry_service)
    registry.register(Services.SETTINGS, settings_service)
    registry.register(Services.TIMER, timer_service)
    registry.register(Services.STATE_MANAGER, state_manager)

    svc = ServiceContainer(
        state=state,
        state_manager=state_manager,
        task=task_service,
        project=project_service,
        time_entry=time_entry_service,
        settings=settings_service,
        timer=timer_service,
    )

    yield svc

    await db.close()
    event_bus.clear()
    registry.clear()


@pytest.fixture
def connect_voice(monkeypatch):
    import json
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock
    from flet_stt import FletStt

    monkeypatch.setattr(FletStt, "page", SimpleNamespace(web=False))

    def connect(view):
        service = view.voice.service
        session = None

        async def invoke(method_name, arguments=None):
            nonlocal session
            if method_name == "initialize":
                return "true"
            if method_name == "listen":
                session = arguments["session_id"]
            return "ok"

        def emit(text, final=False):
            def event(**data):
                return SimpleNamespace(control=service, data=json.dumps(dict(id=session, **data)))

            service.on_session(event(name="result", text=text, transcript=text, final=final))
            if final:
                done = event(name="status", status="done")
                service.on_session(done)
                service.on_status(done)

        service._invoke_method = AsyncMock(side_effect=invoke)
        service.stop = AsyncMock(wraps=service.stop)
        service.cancel = AsyncMock(wraps=service.cancel)
        service.dictate = AsyncMock(wraps=service.dictate)
        view.emit = Mock(side_effect=emit)

    return connect
