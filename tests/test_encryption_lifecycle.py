import asyncio
import base64
import json
import sqlite3
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

import database as db_module
from api import TrebnicAPI
from database import DatabaseError, db
from registry import Services, registry
from services import auth as auth_module
from services.auth import AuthService
from services.claude_service import load_api_key, save_api_key
from services.crypto import ENCRYPTED_PREFIX, crypto
from ui.pages.profile_view import ProfilePage


@pytest.fixture
async def auth(services, tmp_path, monkeypatch):
    await db.close()
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "test.db")
    db._initialized = False
    await db.init_db()
    AuthService.reset_instance()
    registry.register(Services.CRYPTO, crypto)
    instance = AuthService(db.get_setting, db.set_setting)
    try:
        yield instance
    finally:
        AuthService.reset_instance()


async def seed(services):
    await db.save_project({"id": "p", "name": "sample project", "color": "", "icon": ""})
    task = await services.task.add_task("sample title", project_id="p")
    await services.task.append_note(task, "sample note")
    await db.save_daily_note(date(2026, 1, 2), "sample diary")
    await save_api_key("sample local key")
    await db.set_setting("remote_command:test", "sample receipt", encrypt=True)
    return task.id


async def values():
    dump = await db.export_all()
    task, = dump["tasks"]
    project = next(project for project in dump["projects"] if project["id"] == "p")
    assert "claude_api_key" not in dump["settings"]
    return [task["title"], task["notes"], project["name"], dump["daily_notes"][0]["content"],
            await db.get_setting("claude_api_key"), await db.get_setting("remote_command:test")]


async def reopen():
    await db.close()
    AuthService.reset_instance()
    instance = AuthService(db.get_setting, db.set_setting)
    await instance.load_config()
    return instance


async def test_protection_transitions_preserve_all_private_fields(auth, services):
    await seed(services)
    plain = await values()
    await auth.setup_master_password("old password")
    first = await values()
    assert all(value.startswith(ENCRYPTED_PREFIX) for value in first)
    assert list(map(crypto.decrypt_field, first)) == plain
    auth = await reopen()
    assert await auth.unlock_with_password("old password")
    assert await auth.change_master_password("old password", "new password")
    auth = await reopen()
    assert not await auth.unlock_with_password("old password")
    assert await auth.unlock_with_password("new password")
    second = await values()
    assert list(map(crypto.decrypt_field, second)) == plain
    assert all(a != b for a, b in zip(first, second))
    assert await load_api_key() == "sample local key"
    assert await auth.disable_encryption("new password")
    auth = await reopen()
    assert not auth.is_encryption_enabled
    assert await values() == plain


@pytest.mark.parametrize("operation", ["enable", "rotate", "disable"])
async def test_failed_credential_write_restores_old_state_on_disk(auth, services, operation):
    await seed(services)
    if operation != "enable":
        await auth.setup_master_password("old password")
    before = await values()
    async with db._get_connection() as conn:
        await conn.execute("""
            CREATE TRIGGER interrupt_credentials BEFORE INSERT ON settings
            WHEN NEW.key = 'encryption_key_hash'
            BEGIN SELECT RAISE(ABORT, 'interrupted'); END
        """)
        await conn.commit()
    with pytest.raises(DatabaseError):
        if operation == "enable":
            await auth.setup_master_password("new password")
        elif operation == "rotate":
            await auth.change_master_password("old password", "new password")
        else:
            await auth.disable_encryption("old password")
    assert await load_api_key() == "sample local key"
    auth = await reopen()
    assert not await auth.unlock_with_password("new password")
    assert await auth.unlock_with_password("old password") == (operation != "enable")
    assert await load_api_key() == "sample local key"
    assert await values() == before


async def test_legacy_unlock_encrypts_only_previously_plain_fields(auth, services):
    await seed(services)
    await auth.setup_master_password("old password")
    protected = await values()
    await db.set_setting(auth_module.SETTING_FIELDS_MIGRATED, False)
    async with db._transaction() as conn:
        await conn.execute("UPDATE settings SET value=? WHERE key='claude_api_key'", (json.dumps("sample local key"),))
    async with db._get_connection() as conn:
        await conn.execute("UPDATE projects SET name='sample project' WHERE id='p'")
        await conn.commit()
    auth = await reopen()
    profile = ProfilePage(Mock(services=[]), services.state, Mock(), Mock(), Mock(), Mock())
    profile._file_picker = Mock(save_file=AsyncMock())
    profile._export_data(None)
    await profile.page.run_task.call_args.args[0]()
    profile._file_picker.save_file.assert_not_called()
    with pytest.raises(DatabaseError):
        await save_api_key("locked edit")
    assert await auth.unlock_with_password("old password")
    repaired = await values()
    assert [repaired[i] for i in (0, 1, 3, 5)] == [protected[i] for i in (0, 1, 3, 5)]
    assert crypto.decrypt_field(repaired[2]) == "sample project"
    assert crypto.decrypt_field(repaired[4]) == "sample local key"
    auth.lock()
    assert await auth.unlock_with_password("old password")
    assert await values() == repaired


async def test_password_change_rejects_damaged_ciphertext_without_committing(auth, services):
    await seed(services)
    await auth.setup_master_password("old password")
    async with db._transaction() as conn:
        await conn.execute("UPDATE settings SET value=? WHERE key='remote_command:test'", (json.dumps(ENCRYPTED_PREFIX + "broken"),))
    before = await values()
    with pytest.raises(DatabaseError):
        await auth.change_master_password("old password", "new password")
    auth = await reopen()
    assert await auth.unlock_with_password("old password")
    assert not await auth.unlock_with_password("new password")
    assert await values() == before


async def test_writes_queued_during_rotation_use_the_new_key(auth, services, monkeypatch):
    await seed(services)
    await auth.setup_master_password("old password")
    entered, finish = asyncio.Event(), asyncio.Event()
    transaction = db._transaction

    @asynccontextmanager
    async def hold_rotation(*args, **kwargs):
        async with transaction(*args, **kwargs) as conn:
            entered.set()
            await finish.wait()
            yield conn

    monkeypatch.setattr(db, "_transaction", hold_rotation)
    rotate = asyncio.create_task(auth.change_master_password("old password", "new password"))
    await entered.wait()
    writers = asyncio.gather(
        save_api_key("updated key"),
        db.save_daily_note(date(2026, 1, 2), "updated diary"),
        db.save_project({"id": "p", "name": "updated project", "icon": "", "color": ""}),
    )
    await asyncio.sleep(0)
    finish.set()
    assert await rotate
    await writers
    auth = await reopen()
    assert await auth.unlock_with_password("new password")
    data = list(map(crypto.decrypt_field, await values()))
    assert data[2:5] == ["updated project", "updated diary", "updated key"]


async def test_password_change_rewraps_existing_biometric_secret(auth, monkeypatch):
    import services.auth as module
    secret = base64.b64encode(bytes(range(32))).decode("ascii")
    monkeypatch.setattr(module, "KEYRING_AVAILABLE", True)
    monkeypatch.setattr(module, "keyring", SimpleNamespace(get_password=lambda *args: secret), raising=False)
    await auth.setup_master_password("old password")
    auth._config.passkey_enabled = True
    await db.set_setting(module.SETTING_PASSKEY_ENABLED, True)
    assert await auth.change_master_password("old password", "new password")
    wrapped = await db.get_setting(module.SETTING_BIOMETRIC_WRAPPED_KEY)
    salt = base64.b64decode(await db.get_setting(module.SETTING_BIOMETRIC_SALT))
    assert module.unwrap_key_from_biometric(wrapped, bytes(range(32)), salt) == crypto.raw_key
    assert await auth.disable_encryption("new password")
    assert not await db.get_setting(module.SETTING_PASSKEY_ENABLED)
    assert await db.get_setting(module.SETTING_BIOMETRIC_WRAPPED_KEY) is None


def sqlite_files_contain(token):
    database = db_module.DB_PATH
    files = (database, Path(str(database) + "-wal"), Path(str(database) + "-shm"))
    return any(token.encode() in path.read_bytes() for path in files if path.exists())


@pytest.mark.parametrize("legacy", [False, True])
async def test_protection_removes_plaintext_from_active_sqlite_files(auth, legacy):
    stored = "test-diary-marker-7391"
    deleted = "test-former-diary-marker-9531"
    if legacy:
        await auth.setup_master_password("old password")
        await db.set_setting(auth_module.SETTING_FIELDS_MIGRATED, False)
    async with db._get_connection() as conn:
        await conn.execute("PRAGMA secure_delete=OFF")
        for day, marker in [("2026-01-02", stored), ("2026-01-03", deleted)]:
            await conn.execute("INSERT INTO daily_notes(date,content) VALUES (?,?)", (day, marker * 2000))
        await conn.commit()
        await conn.execute_fetchall("PRAGMA wal_checkpoint(TRUNCATE)")
        await conn.execute("DELETE FROM daily_notes WHERE date='2026-01-03'")
        await conn.commit()
        await conn.execute("PRAGMA secure_delete=ON")
    assert sqlite_files_contain(stored) and sqlite_files_contain(deleted)
    if legacy:
        auth = await reopen()
        assert await auth.unlock_with_password("old password")
    else:
        await auth.setup_master_password("old password")
    assert not sqlite_files_contain(stored)
    assert not sqlite_files_contain(deleted)
    assert (await db.get_daily_note(date(2026, 1, 2)))["content"] == stored * 2000


@pytest.mark.parametrize("restart", [False, True])
async def test_open_reader_defers_cleanup_without_undoing_encryption(auth, restart):
    marker = "test-plaintext-marker-8203"
    await db.save_daily_note(date(2026, 1, 2), marker)
    reader = sqlite3.connect(db_module.DB_PATH)
    try:
        reader.execute("BEGIN")
        assert reader.execute("SELECT content FROM daily_notes").fetchone()[0] == marker
        await auth.setup_master_password("old password")
        assert await db.get_setting(auth_module.SETTING_FIELDS_MIGRATED) == auth_module.STORAGE_MIGRATED
        assert crypto.decrypt_field((await db.export_all())["daily_notes"][0]["content"]) == marker
        assert auth._storage_cleanup_task is not None
        if restart:
            AuthService.reset_instance()
            await db.close()
    finally:
        reader.close()
    if restart:
        auth = await reopen()
        assert await auth.unlock_with_password("old password")
    else:
        await asyncio.wait_for(auth._storage_cleanup_task, 8)
    assert await db.get_setting(auth_module.SETTING_FIELDS_MIGRATED) == auth_module.STORAGE_COMPACTED
    assert not sqlite_files_contain(marker)


async def test_notification_writes_require_unlocked_foreground(auth, services, monkeypatch):
    from models.entities import Task
    from services.notification_actions import apply_action
    from services.notification_service import NotificationService

    task_id = await seed(services)
    await auth.setup_master_password("test password")
    monkeypatch.setattr(NotificationService, "_instance", None)
    svc = NotificationService()
    task = Task.from_dict(await db.load_task_by_id(task_id))
    encoded = svc._encode_payload(task_id, svc._task_nudge_payload(task, date.today()))
    event = {"action_id": "task_done", "response_type": "selectedNotificationAction", "payload": encoded}
    assert await apply_action(event) == "locked"
    auth.lock()
    assert await svc.handle_task_notification_action("task_done", task_id, db.data_generation, json.loads(encoded)) == "locked"
    assert not (await db.load_task_by_id(task_id))["is_done"]
    assert await auth.unlock_with_password("test password")
    assert await svc.handle_task_notification_action("task_done", task_id, db.data_generation, json.loads(encoded)) == "done"
    row, = (await db.export_all())["tasks"]
    assert row["is_done"] and row["title"].startswith(ENCRYPTED_PREFIX)
    assert crypto.decrypt_field(row["title"]) == "sample title"


async def test_factory_reset_clears_live_key_before_reseeding(auth, services):
    await seed(services)
    await auth.setup_master_password("old password")
    await services.task.reset()
    assert crypto.raw_key is None
    assert not crypto.protection_enabled
    assert not auth.is_encryption_enabled and not auth.is_unlocked
    assert not await auth.unlock_with_password("old password")
    task = await services.task.add_task("Fresh task")
    snapshot = await db.export_all()
    assert not snapshot["settings"].get("encryption_enabled")
    assert snapshot["tasks"][0]["title"] == "Fresh task"
    assert all(not p["name"].startswith(ENCRYPTED_PREFIX) for p in snapshot["projects"])
    restarted = await reopen()
    assert not restarted.is_encryption_enabled
    assert (await db.load_task_by_id(task.id))["title"] == "Fresh task"


async def test_failed_reset_keeps_live_credentials(auth, services):
    await seed(services)
    await auth.setup_master_password("old password")
    before = await values()
    async with db._get_connection() as conn:
        await conn.execute("CREATE TRIGGER reject_reset BEFORE DELETE ON settings "
                           "BEGIN SELECT RAISE(ABORT, 'no reset'); END")
    with pytest.raises(DatabaseError):
        await services.task.reset()
    assert auth.is_unlocked and auth.is_encryption_enabled
    assert await values() == before
    assert await load_api_key() == "sample local key"


@pytest.mark.parametrize("source", ["profile", "api"])
async def test_protected_restore_unlocks_after_restart(auth, services, source):
    task_id = await seed(services)
    await auth.setup_master_password("old password")
    api = TrebnicAPI(services)
    if source == "profile":
        snapshot = await db.export_all()
        await db.import_all(**{k: snapshot[k] for k in ("projects", "tasks", "time_entries", "daily_notes", "settings")})
    else:
        await api.import_data(await api.export_data())
    restarted = await reopen()
    assert restarted.is_encryption_enabled
    assert await restarted.unlock_with_password("old password")
    task = await db.load_task_by_id(task_id)
    assert (task["title"], task["notes"]) == ("sample title", "sample note")
    assert (await db.get_daily_note(date(2026, 1, 2)))["content"] == "sample diary"
    assert await load_api_key() == "sample local key"


async def test_cancel_during_reset_commit_cannot_leave_live_key(auth, services, monkeypatch):
    await seed(services)
    await auth.setup_master_password("old password")
    entered, release = asyncio.Event(), asyncio.Event()
    commit = db._conn.commit

    async def paused_commit():
        await commit()
        entered.set()
        await release.wait()

    monkeypatch.setattr(db._conn, "commit", paused_commit)
    reset = asyncio.create_task(db.clear_all())
    try:
        await asyncio.wait_for(entered.wait(), 3)
        reset.cancel()
    finally:
        release.set()
    with pytest.raises(asyncio.CancelledError):
        await reset
    assert not auth.is_encryption_enabled and crypto.raw_key is None
    assert not await db.get_setting("encryption_enabled")
    assert not await db.load_projects()


async def test_reject_swapped_fields_and_rollback_migration(auth, services):
    task_id = await seed(services)
    other = await services.task.add_task("second")
    await auth.setup_master_password("old password")
    snapshot = await db.export_all()
    task = next(r for r in snapshot["tasks"] if r["id"] == task_id)
    title = task["title"]
    assert title.startswith("ENC:2:")
    assert crypto.decrypt_field(title, f"tasks.title:{task_id}") == "sample title"
    assert crypto.decrypt_field(title, f"tasks.notes:{task_id}") is None
    assert crypto.decrypt_field(title, f"tasks.title:{other.id}") is None
    task["notes"] = title
    with pytest.raises(DatabaseError):
        await db.import_all(**{k: snapshot[k] for k in ("projects", "tasks", "daily_notes", "settings", "time_entries")})
    assert (await db.load_task_by_id(task_id))["notes"] == "sample note"
    async with db._transaction() as conn:
        await conn.execute("UPDATE tasks SET title=? WHERE id=?", (title, other.id))
    assert (await db.load_task_by_id(other.id))["title"] == "[Locked]"
    with pytest.raises(DatabaseError):
        await auth.change_master_password("old password", "different")


async def test_legacy_ciphertext_is_authenticated_before_upgrade(auth, services):
    task_id = await seed(services)
    await auth.setup_master_password("old password")
    legacy = crypto.encrypt_field("legacy")
    assert legacy.startswith("ENC:1:")
    async with db._transaction() as conn:
        await conn.execute("UPDATE tasks SET title=? WHERE id=?", (legacy, task_id))
    await db.set_setting(auth_module.SETTING_FIELDS_MIGRATED, 2)
    auth = await reopen()
    assert await auth.unlock_with_password("old password")
    assert (await db.load_task_by_id(task_id))["title"] == "legacy"
    assert (await values())[0].startswith("ENC:2:")
    async with db._transaction() as conn:
        await conn.execute("UPDATE tasks SET title='ENC:1:broken'")
    await db.set_setting(auth_module.SETTING_FIELDS_MIGRATED, 2)
    auth = await reopen()
    with pytest.raises(DatabaseError):
        await auth.unlock_with_password("old password")
    assert not auth.is_unlocked
    assert await db.get_setting(auth_module.SETTING_FIELDS_MIGRATED) == 2


async def test_cold_writes_check_disk_even_without_registry(auth, services, monkeypatch):
    await seed(services)
    await auth.setup_master_password("old password")
    before = await values()
    auth.lock()
    crypto.protection_enabled = False
    original = registry.get
    monkeypatch.setattr(registry, "get", lambda key: None if key == Services.CRYPTO else original(key))
    for write in (db.save_daily_note(date.today(), "new"), save_api_key("new"),
                  db.set_setting("claude_api_key", "new"), db.set_setting("remote_command:id", "new"),
                  db.save_project({"id": "p", "name": "new", "color": "", "icon": ""}),
                  services.task.add_task("new")):
        with pytest.raises(DatabaseError):
            await write
    assert await values() == before


async def test_stored_kdf_and_unknown_method(auth, monkeypatch):
    from services import crypto as crypto_module

    with monkeypatch.context() as patch:
        patch.setattr(crypto_module, "ARGON2_AVAILABLE", False)
        await auth.setup_master_password("old password")
    auth = await reopen()
    assert await auth.unlock_with_password("old password")
    await db.set_setting(auth_module.SETTING_KDF_METHOD, "bogus")
    auth = await reopen()
    assert not await auth.unlock_with_password("old password")


async def test_no_prompt_never_retrieves_a_biometric_secret(monkeypatch):
    monkeypatch.setattr(auth_module, "KEYRING_AVAILABLE", True)
    monkeypatch.setattr(auth_module, "_is_android", True)
    monkeypatch.setattr(auth_module, "ANDROID_BIOMETRIC_AVAILABLE", False)
    monkeypatch.setattr(auth_module.sys, "platform", "linux")
    backend = Mock()
    monkeypatch.setattr(auth_module, "keyring", backend, raising=False)
    service = auth_module.PasskeyService()
    assert not service.is_available
    assert await service.retrieve_key_with_biometric("id", AsyncMock()) is None
    backend.get_password.assert_not_called()


async def test_legacy_snapshots_removed_by_encryption_and_reset(auth, services, tmp_path):
    await services.task.add_task("private")
    async with db._get_connection() as conn:
        for column in ("reminder_time", "reminder_weekdays", "postponements",
                       "initial_estimated_seconds", "is_failed"):
            await conn.execute(f"ALTER TABLE tasks DROP COLUMN {column}")
        await conn.commit()
    await db.close()
    await db.init_db()
    snapshots = list(tmp_path.glob("trebnic-before-*.db"))
    assert len(snapshots) == 2
    export = tmp_path / "trebnic-before-personal.db"
    export.write_bytes(b"personal")
    await auth.setup_master_password("temporary password")
    for path in snapshots:
        assert not path.exists()
        path.touch()
    await services.task.reset()
    assert not any(path.exists() for path in snapshots)
    assert export.read_bytes() == b"personal"
