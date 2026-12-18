from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from database import BackupPasswordRequired, DatabaseError, db
from i18n import t
from models.entities import AppState
from ui.pages.profile_view import ProfilePage


@pytest.mark.parametrize("data", [
    b'{}', b'{"version":1}', b'{"projects": [], "tasks": [null]}',
    b'{"version":2,"projects":[],"tasks":[]}', b'{"projects":[],"tasks":[],"settings":[]}',
])
async def test_unrelated_json_cannot_replace_data(data):
    page = Mock(services=[])
    profile = ProfilePage(page, AppState(), Mock(), Mock(), Mock(), Mock())
    profile._file_picker = Mock(pick_files=AsyncMock(return_value=[SimpleNamespace(bytes=data)]))
    profile._import_data(None)
    await page.run_task.call_args.args[0]()
    page.show_dialog.assert_not_called()
    profile.snack.show.assert_called_once()


async def test_restore_keeps_feedback_configuration_local(services):
    await db.set_setting("resend_api_key", "device-key")
    await db.set_setting("feedback_email", "device@example.invalid")
    settings = (await db.export_all())["settings"]
    assert "feedback_email" not in settings and "resend_api_key" not in settings
    await db.import_all([], [], [], [], {"feedback_email": "other@example.invalid", "resend_api_key": "old"})
    assert await db.get_setting("feedback_email") == "device@example.invalid"
    assert await db.feedback_key() == "device-key"


async def test_unsuccessful_restore_preserves_existing_data(services):
    task = await services.task.add_task("Example")
    with pytest.raises(DatabaseError):
        await db.import_all([{}], [], [], [], {})
    assert (await db.load_task_by_id(task.id))["title"] == task.title


async def test_profile_retries_encrypted_backup_in_place(monkeypatch):
    page = Mock(services=[])
    service = Mock(reload_state_async=AsyncMock())
    profile = ProfilePage(page, AppState(), service, Mock(), Mock(), Mock())
    content = b'{"version":1,"field_format":"storage","projects":[],"tasks":[]}'
    profile._file_picker = Mock(pick_files=AsyncMock(return_value=[SimpleNamespace(bytes=content)]))
    restore = AsyncMock(side_effect=[BackupPasswordRequired(), BackupPasswordRequired(), None])
    monkeypatch.setattr(db, "import_all", restore)
    profile._import_data(None)
    await page.run_task.call_args.args[0]()

    dialog = page.show_dialog.call_args.args[0]
    password = dialog.content.content.controls[1]
    confirm = dialog.actions[-1]
    assert not password.visible
    await confirm.on_click(None)
    assert password.visible and not confirm.disabled
    assert restore.await_args.kwargs["stored_fields"]
    assert restore.await_args.kwargs["backup_password"] is None
    password.value = "incorrect sample"
    await confirm.on_click(None)
    assert password.error == t("incorrect_password") and not password.value
    page.pop_dialog.assert_not_called()
    service.reload_state_async.assert_not_awaited()
    password.value = "correct sample"
    await confirm.on_click(None)
    assert restore.await_args.kwargs["backup_password"] == "correct sample"
    service.reload_state_async.assert_awaited_once()
    page.pop_dialog.assert_called_once()
