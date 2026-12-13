from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from services.notification_service import NotificationService
from ui import app_initializer


@pytest.mark.asyncio
@pytest.mark.parametrize("encrypted,unlocked", [(False, False), (True, False), (True, True)])
async def test_auth_ready_before_notification_start(monkeypatch, encrypted, unlocked):
    initializer = app_initializer.AppInitializer(SimpleNamespace(run_task=Mock(), platform="android"))
    auth = SimpleNamespace(is_encryption_enabled=False, is_unlocked=False)

    async def load_auth():
        auth.is_encryption_enabled = encrypted
        auth.is_unlocked = unlocked

    auth.initialize = AsyncMock(side_effect=load_auth)
    initializer.components.auth_ctrl = auth
    for name in (
        "_register_core_services", "_setup_page", "_init_auth", "_init_navigation",
        "_init_ui_components", "_init_task_handler",
    ):
        monkeypatch.setattr(initializer, name, Mock())
    monkeypatch.setattr(initializer, "_init_services", AsyncMock())
    monkeypatch.setattr(initializer, "_init_timer_controller", AsyncMock())
    monkeypatch.setattr(NotificationService, "_instance", None)
    service = NotificationService()
    monkeypatch.setattr(app_initializer, "notification_service", service)
    monkeypatch.setattr(app_initializer.registry, "register", Mock())
    monkeypatch.setattr(service, "request_reschedule", Mock())

    def start():
        auth.initialize.assert_awaited_once()
        assert service._is_app_locked() == (encrypted and not unlocked)

    monkeypatch.setattr(service, "start_scheduler", Mock(side_effect=start))
    await initializer.initialize()
    service.start_scheduler.assert_not_called()
    initializer.start_notifications()
    service.start_scheduler.assert_called_once()


@pytest.mark.asyncio
async def test_ready_auth_is_not_reloaded(monkeypatch):
    import app

    auth = SimpleNamespace(
        is_initialized=True, initialize=AsyncMock(), is_encryption_enabled=False,
        is_unlocked=False, needs_unlock=False, set_unlock_callback=Mock(),
        set_lock_callback=Mock(),
    )
    monkeypatch.setattr(app, "notification_service", Mock())
    await app.TrebnicApp._init_auth(SimpleNamespace(auth_ctrl=auth))
    auth.initialize.assert_not_awaited()
