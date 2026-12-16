import base64
from datetime import date
from unittest.mock import Mock

import pytest

from api import TrebnicAPI
from database import BackupPasswordRequired, DatabaseError, db
from registry import Services, registry
from services.claude_service import load_api_key, save_api_key
from services.crypto import (
    ARGON2_AVAILABLE, CRYPTO_AVAILABLE, CryptoService, ENCRYPTED_PREFIX,
    derive_key_argon2, derive_key_pbkdf2,
)


TABLES = ("projects", "tasks", "time_entries", "daily_notes", "settings")


async def restore_profile(snapshot, password=None):
    await db.import_all(
        **{key: snapshot[key] for key in TABLES},
        stored_fields=db.backup_uses_stored_fields(snapshot),
        backup_password=password,
    )


@pytest.mark.parametrize("legacy", [False, True])
async def test_profile_backup_keeps_plain_chat_key_local(services, legacy):
    await save_api_key("source-example")
    await db.set_setting("language", "ro")
    snapshot = await db.export_all()
    assert "claude_api_key" not in snapshot["settings"]
    assert snapshot["settings"]["language"] == "ro"

    await save_api_key("destination-example")
    if legacy:
        snapshot["settings"]["claude_api_key"] = "source-example"
    await restore_profile(snapshot)
    assert await load_api_key() == "destination-example"


@pytest.fixture
def unlocked(services):
    if not CRYPTO_AVAILABLE:
        pytest.skip("cryptography unavailable")
    crypto = CryptoService()
    crypto.set_key(bytes(range(32)))
    registry.register(Services.CRYPTO, crypto)
    yield crypto
    crypto.lock()


@pytest.mark.parametrize("legacy", [False, True])
async def test_protected_profile_backup_restores_each_field_once(services, unlocked, legacy):
    await db.set_setting("encryption_enabled", True)
    verifier = unlocked.get_key_verification_hash()
    await db.set_setting("encryption_key_hash", verifier)
    await db.save_project({"id": "sample", "name": "Sample project", "icon": "", "color": ""})
    task = await services.task.add_task("Sample title", project_id="sample")
    await services.task.append_note(task, "Sample note")
    note_date = date(2026, 1, 4)
    await db.save_daily_note(note_date, "Sample diary")
    snapshot = await db.export_all()
    if legacy:
        del snapshot["field_format"]
    stored = snapshot["tasks"][0]
    project = next(p for p in snapshot["projects"] if p["id"] == "sample")
    for field in (stored["title"], stored["notes"], project["name"], snapshot["daily_notes"][0]["content"]):
        assert field.startswith(ENCRYPTED_PREFIX)

    await restore_profile(snapshot)
    task_row = await db.load_task_by_id(task.id)
    assert (task_row["title"], task_row["notes"]) == ("Sample title", "Sample note")
    assert next(p["name"] for p in await db.load_projects() if p["id"] == "sample") == "Sample project"
    assert (await db.get_daily_note(note_date))["content"] == "Sample diary"
    assert (await db.export_all())["tasks"][0]["title"] == stored["title"]
    assert await db.get_setting("encryption_key_hash") == verifier


@pytest.mark.parametrize("legacy", [False, True])
async def test_plain_api_backup_preserves_text_and_local_unlock(services, unlocked, legacy):
    await db.set_setting("encryption_enabled", True)
    verifier = unlocked.get_key_verification_hash()
    await db.set_setting("encryption_key_hash", verifier)
    await db.set_setting("encryption_salt", "local-test-salt")
    api = TrebnicAPI(services)
    title = ENCRYPTED_PREFIX + "literal text"
    task = await api.add_task(title)
    snapshot = await api.export_data()
    if legacy:
        del snapshot["field_format"]
    assert snapshot["tasks"][0]["title"] == title
    await api.import_data(snapshot)
    assert (await db.load_task_by_id(task.id))["title"] == title
    assert await db.get_setting("encryption_enabled") is True
    assert await db.get_setting("encryption_key_hash") == verifier
    assert await db.get_setting("encryption_salt") == "local-test-salt"


@pytest.mark.parametrize("failure", ["wrong-key", "damaged-field", "locked", "unregistered"])
async def test_unreadable_backup_keeps_data_and_timer(services, unlocked, failure, monkeypatch):
    await db.set_setting("encryption_enabled", True)
    await db.set_setting("encryption_key_hash", unlocked.get_key_verification_hash())
    task = await services.task.add_task("Before backup")
    snapshot = await db.export_all()
    if failure == "wrong-key":
        unlocked.set_key(bytes(reversed(range(32))))
        await db.set_setting("encryption_key_hash", unlocked.get_key_verification_hash())
    elif failure == "damaged-field":
        snapshot["tasks"][0]["notes"] = ENCRYPTED_PREFIX + "bad"
    await services.task.add_task("After backup")
    if failure == "locked":
        unlocked.lock()
    elif failure == "unregistered":
        registry.register(Services.CRYPTO, None)
    timer = Mock()
    monkeypatch.setattr(services.timer, "restoring_backup", timer, raising=False)
    before = await db.export_all()
    with pytest.raises(DatabaseError):
        await restore_profile(snapshot)
    timer.assert_not_called()
    after = await db.export_all()
    assert after["tasks"] == before["tasks"]
    assert after["settings"] == before["settings"]
    assert any(row["id"] == task.id for row in after["tasks"])


@pytest.mark.parametrize(("method", "protected_destination", "via_api"), [
    ("pbkdf2", False, False),
    ("pbkdf2", True, False),
    ("pbkdf2", True, True),
    pytest.param("argon2", True, False, marks=pytest.mark.skipif(not ARGON2_AVAILABLE, reason="Argon2 unavailable")),
])
async def test_password_restores_legacy_backup_to_another_installation(
    services, unlocked, method, protected_destination, via_api,
):
    salt = bytes(reversed(range(32)))
    password = "test backup password"
    derive = derive_key_argon2 if method == "argon2" else derive_key_pbkdf2
    unlocked.set_key(derive(password, salt))
    await db.set_setting("encryption_enabled", True)
    await db.set_setting("encryption_salt", base64.b64encode(salt).decode())
    await db.set_setting("encryption_kdf_method", method)
    await db.set_setting("encryption_key_hash", unlocked.get_key_verification_hash())
    await db.set_setting("biometric_wrapped_key", "source-device-only")
    await save_api_key("source-example")
    await db.set_setting("remote_command:sample", '{"status":"applied"}')
    task = await services.task.add_task("Sample protected task")
    snapshot = await db.export_all()
    assert "claude_api_key" not in snapshot["settings"]
    snapshot["settings"]["claude_api_key"] = await db.get_setting("claude_api_key")
    del snapshot["field_format"]

    await db.clear_all()
    local_key = bytes(range(32)) if protected_destination else None
    if local_key:
        unlocked.set_key(local_key)
        await db.set_setting("encryption_enabled", True)
        await db.set_setting("encryption_salt", "local-salt")
        await db.set_setting("encryption_key_hash", unlocked.get_key_verification_hash())
        await db.set_setting("biometric_wrapped_key", "local-device-only")
        await save_api_key("destination-example")
    else:
        unlocked.lock()
    existing = await services.task.add_task("Local record")
    api = TrebnicAPI(services)
    for candidate in (None, "incorrect"):
        with pytest.raises(BackupPasswordRequired):
            if via_api:
                await api.import_data(snapshot, backup_password=candidate)
            else:
                await restore_profile(snapshot, candidate)
        assert (await db.load_task_by_id(existing.id))["title"] == "Local record"

    if via_api:
        await api.import_data(snapshot, backup_password=password)
    else:
        await restore_profile(snapshot, password)
    assert unlocked.raw_key == local_key
    assert (await db.load_task_by_id(task.id))["title"] == "Sample protected task"
    restored = await db.export_all()
    raw_title = restored["tasks"][0]["title"]
    assert raw_title.startswith(ENCRYPTED_PREFIX) is protected_destination
    assert raw_title != snapshot["tasks"][0]["title"]
    if protected_destination:
        assert restored["settings"]["encryption_salt"] == "local-salt"
        assert restored["settings"]["biometric_wrapped_key"] == "local-device-only"
    else:
        assert "encryption_enabled" not in restored["settings"]
        assert "biometric_wrapped_key" not in restored["settings"]
    assert await load_api_key() == ("destination-example" if protected_destination else None)
    assert "claude_api_key" not in restored["settings"]
    if not via_api:
        value = restored["settings"]["remote_command:sample"]
        assert value.startswith(ENCRYPTED_PREFIX) is protected_destination
        assert unlocked.decrypt_if_encrypted(value) == '{"status":"applied"}'


@pytest.mark.parametrize("field", ["due_date", "recurrence_end_date", "reading_since", "date", "account_created"])
async def test_invalid_calendar_data_precedes_replacement(services, field, monkeypatch):
    task = await services.task.add_task("Retained")
    note_date = date(2026, 1, 4)
    await db.save_daily_note(note_date, "Retained note")
    snapshot = await db.export_all()
    snapshot["tasks"][0]["title"] = "Incoming"
    record = snapshot["tasks"][0]
    if field == "date":
        record = snapshot["daily_notes"][0]
    elif field == "account_created":
        record = snapshot["settings"]
    record[field] = "2026-02-31"
    timer = Mock()
    monkeypatch.setattr(services.timer, "restoring_backup", timer, raising=False)
    with pytest.raises(DatabaseError, match=field):
        await restore_profile(snapshot)
    timer.assert_not_called()
    assert (await db.load_task_by_id(task.id))["title"] == "Retained"
    assert (await db.get_daily_note(note_date))["content"] == "Retained note"


@pytest.mark.parametrize("data", [
    {}, {"version": 1}, {"version": 1, "projects": []}, {"version": 1, "tasks": []},
    {"version": True, "projects": [], "tasks": []},
    {"version": 1, "projects": [], "tasks": [], "settings": []},
])
async def test_incomplete_api_snapshot_preserves_data(services, data):
    task = await services.task.add_task("Keep")
    generation = db.data_generation
    with pytest.raises(ValueError):
        await TrebnicAPI(services).import_data(data)
    assert db.data_generation == generation
    assert (await db.load_task_by_id(task.id))["title"] == task.title


@pytest.mark.parametrize("fault", ["language", "resend_api_key", "default_estimated_minutes",
                                   "duplicate_note", "duplicate_project",
                                   "reminder_weekdays", "recurrence_weekdays", "missing_project"])
async def test_invalid_snapshot_preserves_profile(services, fault):
    task = await services.task.add_task("Keep")
    await db.save_daily_note(date.today(), "Keep note")
    generation = db.data_generation
    data = await db.export_all()
    data["tasks"][0]["title"] = "Incoming"
    if fault == "duplicate_note":
        data["daily_notes"].append(dict(data["daily_notes"][0], content="Other"))
    elif fault == "duplicate_project":
        data["projects"].append(dict(data["projects"][0], name="Other"))
    elif fault == "missing_project":
        data["tasks"][0]["project_id"] = "missing"
    elif fault.endswith("_weekdays"):
        data["tasks"][0][fault] = [9]
    else:
        data["settings"][fault] = ["invalid"]
    with pytest.raises(DatabaseError):
        await restore_profile(data)
        await services.task.reload_state_async()
    assert db.data_generation == generation
    assert (await db.load_task_by_id(task.id))["title"] == task.title
    assert (await db.get_daily_note(date.today()))["content"] == "Keep note"


async def test_feedback_key_never_crosses_profile_boundary(services):
    await db.set_setting("resend_api_key", "source-example")
    data = await db.export_all()
    assert "resend_api_key" not in data["settings"]
    data["settings"]["resend_api_key"] = "old-backup"
    await db.set_setting("resend_api_key", "local-example")
    await restore_profile(data)
    assert await db.feedback_key() == "local-example"
    assert "resend_api_key" not in (await db.export_all())["settings"]


async def test_feedback_key_encrypted_migrated_and_locked(services, unlocked):
    from database.helpers import LockedDataWriteError

    await db.set_setting("encryption_enabled", True)
    await db.set_setting("encryption_key_hash", unlocked.get_key_verification_hash())
    async with db._transaction() as conn:
        await conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
                           ("resend_api_key", '"legacy"'))
    assert await db.feedback_key() == "legacy"
    assert (await db.get_setting("resend_api_key")).startswith(ENCRYPTED_PREFIX)
    await db.set_setting("resend_api_key", "secret")
    assert await db.feedback_key() == "secret"
    assert "resend_api_key" not in (await db.export_all())["settings"]
    unlocked.lock()
    assert await db.feedback_key() is None
    with pytest.raises(LockedDataWriteError):
        await db.set_setting("resend_api_key", "lost")
