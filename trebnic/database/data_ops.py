import asyncio
import base64
import json
import sqlite3
import logging
from contextlib import nullcontext
from datetime import date, datetime
from uuid import uuid4
from typing import Any, Dict, List, Optional

from database.helpers import (
    ALARM_GENERATION_SETTING,
    ALARM_ID_SETTINGS,
    LOCAL_CREDENTIALS,
    DATA_GENERATION_SETTING,
    BackupPasswordRequired,
    DatabaseError,
    _encrypt_field,
    require_write_key,
)
from registry import Services, registry
from project_colors import reconcile_colors

logger = logging.getLogger(__name__)

class DataOpsMixin:
    """Seed, clear, import/export, and re-encryption operations mixin."""

    async def export_all(self) -> Dict[str, Any]:
        """Export backup data without chat credentials."""
        try:
            async with self._get_connection() as conn:
                projects = []
                async with conn.execute("SELECT id, name, icon, color FROM projects") as cur:
                    projects = [dict(r) async for r in cur]

                tasks = []
                async with conn.execute(
                    "SELECT id, title, spent_seconds, estimated_seconds, project_id, due_date, is_done, "
                    "recurrent, recurrence_interval, recurrence_frequency, recurrence_weekdays, notes, "
                    "sort_order, recurrence_end_type, recurrence_end_date, recurrence_from_completion, "
                    "is_draft, completed_at, created_at, reminder_time, reminder_weekdays, initial_estimated_seconds, postponements, "
                    "is_failed, points_time_baseline_seconds, points_excluded, reading_since, series_id, recurrence_month_day FROM tasks"
                ) as cur:
                    for r in await cur.fetchall():
                        row = dict(r)
                        row["reminder_weekdays"] = json.loads(row.get("reminder_weekdays") or "[]")
                        weekdays = row.get("recurrence_weekdays", "[]")
                        if isinstance(weekdays, str):
                            row["recurrence_weekdays"] = json.loads(weekdays)
                        tasks.append(row)

                time_entries = []
                async with conn.execute(
                    "SELECT id, task_id, start_time, end_time, heartbeat_at FROM time_entries"
                ) as cur:
                    time_entries = [dict(r) async for r in cur]

                daily_notes = []
                async with conn.execute("SELECT date, content, updated_at FROM daily_notes") as cur:
                    daily_notes = [dict(r) async for r in cur]

                settings: Dict[str, Any] = {}
                async with conn.execute(
                    "SELECT key, value FROM settings WHERE key NOT GLOB 'remote_command:*' AND key NOT IN (?,?,?,?,?,?,?)",
                    (*LOCAL_CREDENTIALS, "feedback_email", DATA_GENERATION_SETTING, ALARM_GENERATION_SETTING, *ALARM_ID_SETTINGS),
                ) as cur:
                    for r in await cur.fetchall():
                        settings[r["key"]] = json.loads(r["value"])

                return {
                    "export_date": datetime.now().isoformat(),
                    "field_format": "storage",
                    "version": 1,
                    "projects": projects,
                    "tasks": tasks,
                    "time_entries": time_entries,
                    "daily_notes": daily_notes,
                    "settings": settings,
                }
        except (sqlite3.Error, ValueError, KeyError, TypeError) as e:
            logger.error(f"Error exporting data: {e}")
            raise DatabaseError(f"Failed to export data: {e}") from e

    async def seed_default_data(self) -> None:
        """Insert default seed data after factory reset.

        Seeds only the three default projects. New users start with an empty
        task board.
        """
        try:
            default_projects = [
                {"id": "personal", "name": "Personal", "icon": "📋", "color": "#2196f3"},
                {"id": "work", "name": "Work", "icon": "💼", "color": "#9c27b0"},
                {"id": "sport", "name": "Sport", "icon": "🏋️", "color": "#4caf50"},
            ]
            for project in default_projects:
                await self.save_project(project)

        except (sqlite3.Error, ValueError, KeyError, TypeError) as e:
            logger.error(f"Error seeding default data: {e}")
            raise DatabaseError(f"Failed to seed default data: {e}") from e

    async def clear_all(self) -> None:
        from services.auth import AuthService

        async def clear():
            async with self._transaction(replace_data=True) as conn:
                self.remove_migration_backups()
                for table in ("time_entries", "tasks", "projects", "daily_notes", "notification_actions"):
                    await conn.execute(f"DELETE FROM {table}")
                await conn.execute("DELETE FROM settings WHERE key NOT IN (?,?)", ALARM_ID_SETTINGS)
            AuthService.forget_configuration()

        try:
            timer = registry.get(Services.TIMER)
            async with self.generation_lock, (timer.restoring_backup() if timer else nullcontext()):
                operation = asyncio.create_task(clear())
                try:
                    await asyncio.shield(operation)
                except asyncio.CancelledError:
                    await operation
                    raise
        except (sqlite3.Error, ValueError, KeyError, TypeError) as e:
            logger.error(f"Error clearing database: {e}")
            raise DatabaseError(f"Failed to clear database: {e}") from e

    @staticmethod
    def validate_backup_shape(data: Any, *, allow_legacy: bool = False) -> None:
        if not isinstance(data, dict):
            raise ValueError("Expected a backup object")
        version = data.get("version", 1 if allow_legacy else None)
        if type(version) is not int or version != 1:
            raise ValueError(f"Unsupported export version: {version}")
        if not {"projects", "tasks"} <= data.keys():
            raise ValueError("Backup requires projects and tasks")
        for table in ("projects", "tasks", "time_entries", "daily_notes"):
            rows = data.get(table, [])
            if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                raise ValueError(f"Invalid backup table: {table}")
        if not isinstance(data.get("settings", {}), dict):
            raise ValueError("Invalid backup settings")

    @staticmethod
    def backup_uses_stored_fields(data: Dict[str, Any]) -> bool:
        field_format = data.get("field_format")
        if field_format is None:
            return "export_date" in data or bool(data.get("settings", {}).get("encryption_enabled"))
        if field_format not in ("storage", "plaintext"):
            raise DatabaseError("Unknown backup field format")
        return field_format == "storage"

    @staticmethod
    def _backup_decryptor(settings, password):
        from services import auth, crypto as crypto_module

        verifier = settings.get(auth.SETTING_KEY_VERIFICATION)
        if not isinstance(verifier, str) or not verifier.isascii():
            raise DatabaseError("Missing or invalid backup key verifier")
        try:
            salt = base64.b64decode(settings[auth.SETTING_ENCRYPTION_SALT], validate=True)
        except (KeyError, TypeError, ValueError) as exc:
            raise DatabaseError("Invalid backup encryption salt") from exc
        if len(salt) != crypto_module.SALT_LENGTH or not crypto_module.CRYPTO_AVAILABLE:
            raise DatabaseError("Cannot read backup encryption")
        method = settings.get(auth.SETTING_KDF_METHOD)
        if method not in (None, "argon2", "pbkdf2"):
            raise DatabaseError("Unknown backup key derivation method")
        if method == "argon2" and not crypto_module.ARGON2_AVAILABLE:
            raise DatabaseError("This backup requires Argon2")
        if not password:
            raise BackupPasswordRequired("Backup password required")
        derivations = []
        if method != "pbkdf2" and crypto_module.ARGON2_AVAILABLE:
            derivations.append(crypto_module.derive_key_argon2)
        if method != "argon2":
            derivations.append(crypto_module.derive_key_pbkdf2)
        for derive in derivations:
            key = derive(password, salt)
            if crypto_module.verify_key(key, verifier):
                return crypto_module.crypto.make_field_decryptor(key)
        raise BackupPasswordRequired("Incorrect backup password")

    async def import_all(
        self,
        projects: List[Dict],
        tasks: List[Dict],
        time_entries: List[Dict],
        daily_notes: List[Dict],
        settings: Dict[str, Any],
        *,
        stored_fields: bool = True,
        backup_password: Optional[str] = None,
        allowed_settings: Optional[set[str]] = None,
    ) -> None:
        """Restore atomically, retaining local credentials."""
        from services import auth
        from services.crypto import ENCRYPTED_PREFIX, ENCRYPTED_PREFIXES

        local_keys = (
            auth.SETTING_ENCRYPTION_ENABLED, auth.SETTING_ENCRYPTION_SALT, auth.SETTING_KEY_VERIFICATION,
            auth.SETTING_KDF_METHOD, auth.SETTING_PASSKEY_ENABLED, auth.SETTING_BIOMETRIC_WRAPPED_KEY,
            auth.SETTING_BIOMETRIC_SALT, auth.SETTING_FIELDS_MIGRATED, *LOCAL_CREDENTIALS,
            "feedback_email", DATA_GENERATION_SETTING, ALARM_GENERATION_SETTING, *ALARM_ID_SETTINGS,
        )
        crypto = registry.get(Services.CRYPTO)
        prepared_key = crypto.raw_key if crypto is not None else None
        backup_decrypt = None

        def prepare_field(value, context):
            if not isinstance(value, str):
                raise DatabaseError("Invalid text in backup")
            if stored_fields and value.startswith(ENCRYPTED_PREFIXES):
                bound = value.startswith(ENCRYPTED_PREFIX)
                decrypt = backup_decrypt or (crypto.decrypt_field if crypto is not None else None)
                plain = decrypt(value, context if bound else None) if decrypt else None
                if plain is None:
                    raise DatabaseError("Invalid encrypted backup field")
                if bound and backup_decrypt is None:
                    return value
                value = plain
            return _encrypt_field(value, context)

        try:
            self._validate_import(projects, tasks, time_entries, daily_notes, settings)
            if await self.get_setting(auth.SETTING_ENCRYPTION_ENABLED, False):
                local_hash = await self.get_setting(auth.SETTING_KEY_VERIFICATION)
                if crypto is None or not local_hash or not crypto.verify_key(local_hash):
                    raise DatabaseError("Unlock before restoring a backup")
            if stored_fields and settings.get(auth.SETTING_ENCRYPTION_ENABLED):
                backup_hash = settings.get(auth.SETTING_KEY_VERIFICATION)
                if crypto is None or not backup_hash or not crypto.verify_key(backup_hash):
                    backup_decrypt = await asyncio.to_thread(self._backup_decryptor, settings, backup_password)

            projects = [dict(p, name=prepare_field(p["name"], f"projects.name:{p['id']}")) for p in projects]
            reconcile_colors(projects)
            tasks = [dict(t, title=prepare_field(t["title"], f"tasks.title:{t['id']}"),
                          notes=prepare_field(t.get("notes") or "", f"tasks.notes:{t['id']}")) for t in tasks]
            daily_notes = [dict(n, content=prepare_field(n.get("content") or "", f"daily_notes.content:{n['date']}")) for n in daily_notes]
            settings = {
                key: value
                for key, value in settings.items()
                if not key.startswith("remote_command:") and key not in local_keys and (allowed_settings is None or key in allowed_settings)
            }
            timer = registry.get(Services.TIMER)
            async with self.generation_lock, (timer.restoring_backup() if timer else nullcontext()), self._transaction(replace_data=True) as conn:
                await require_write_key(conn)
                if registry.get(Services.CRYPTO) is not crypto or (crypto.raw_key if crypto is not None else None) != prepared_key:
                    raise DatabaseError("Encryption changed during import; retry the restore")
                for table in ("time_entries", "tasks", "projects", "daily_notes", "notification_actions"):
                    await conn.execute(f"DELETE FROM {table}")
                placeholders = ",".join("?" for _ in local_keys)
                await conn.execute(f"DELETE FROM settings WHERE key NOT IN ({placeholders})", local_keys)
                for p in projects:
                    await conn.execute(
                        "INSERT INTO projects (id, name, icon, color) VALUES (?, ?, ?, ?)",
                        (p["id"], p["name"], p.get("icon", ""), p.get("color", "")),
                    )

                # Tasks with explicit IDs
                for t in tasks:
                    weekdays = json.dumps(t.get("recurrence_weekdays", []))
                    due = t.get("due_date")
                    if isinstance(due, date):
                        due = due.isoformat()
                    rec_end = t.get("recurrence_end_date")
                    if isinstance(rec_end, date):
                        rec_end = rec_end.isoformat()
                    completed_at = t.get("completed_at")
                    if isinstance(completed_at, (date, datetime)):
                        completed_at = completed_at.isoformat()
                    created_at = t.get("created_at")
                    if isinstance(created_at, date):
                        created_at = created_at.isoformat()
                    await conn.execute(
                        "INSERT INTO tasks "
                        "(id,title,spent_seconds,estimated_seconds,project_id,"
                        "due_date,is_done,recurrent,recurrence_interval,recurrence_frequency,"
                        "recurrence_weekdays,notes,sort_order,recurrence_end_type,"
                        "recurrence_end_date,recurrence_from_completion,is_draft,completed_at,reminder_time,reminder_weekdays,"
                        "reading_since,series_id,recurrence_month_day,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            t["id"], t["title"], t.get("spent_seconds", 0),
                            t.get("estimated_seconds", 0), t.get("project_id"),
                            due, t.get("is_done", 0), t.get("recurrent", 0),
                            t.get("recurrence_interval", 1),
                            t.get("recurrence_frequency", "weeks"),
                            weekdays, t["notes"], t.get("sort_order", 0),
                            t.get("recurrence_end_type", "never"), rec_end,
                            t.get("recurrence_from_completion", 0),
                            t.get("is_draft", 0), completed_at,
                            t.get("reminder_time"), json.dumps(t.get("reminder_weekdays", [])),
                            t.get("reading_since"),
                            (t.get("series_id") or uuid4().hex) if t.get("recurrent") else None,
                            t.get("recurrence_month_day"), created_at,
                        ),
                    )

                    baseline = t.get("initial_estimated_seconds")
                    if baseline is None and not t.get("is_draft") and (t.get("estimated_seconds", 0) > 0 or t.get("is_done")):
                        baseline = t.get("estimated_seconds", 0)
                    await conn.execute("UPDATE tasks SET initial_estimated_seconds=?,postponements=?,is_failed=? WHERE id=?",
                        (baseline, t.get("postponements", 0), int(bool(t.get("is_failed")) and bool(t.get("is_done"))), t["id"]))
                    await conn.execute("UPDATE tasks SET points_time_baseline_seconds=?,points_excluded=? WHERE id=?",
                        (t.get("points_time_baseline_seconds", t.get("spent_seconds", 0)),
                         t.get("points_excluded", t.get("is_done", 0)), t["id"]))

                await self._backfill_month_days(conn)

                # Time entries with explicit IDs
                for e in time_entries:
                    await conn.execute(
                        "INSERT INTO time_entries (id, task_id, start_time, end_time, heartbeat_at) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (e["id"], e["task_id"], e["start_time"], e["end_time"],
                         e.get("heartbeat_at")),
                    )

                # Daily notes
                for n in daily_notes:
                    note_date = n["date"]
                    if isinstance(note_date, date) and not isinstance(note_date, str):
                        note_date = note_date.isoformat()
                    updated_at = n.get("updated_at") or datetime.now().isoformat()
                    await conn.execute(
                        "INSERT INTO daily_notes (date, content, updated_at) VALUES (?, ?, ?)",
                        (note_date, n["content"], updated_at),
                    )

                for key, value in settings.items():
                    await conn.execute(
                        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                        (key, json.dumps(value)),
                    )

                # spent_seconds is canonical: reconcile from imported entries. This
                # preserves entry-less legacy spent (synthesizes a backing entry)
                # instead of zeroing it, matching the schema-migration behavior.
                await self._reconcile_spent_seconds(conn)
        except (sqlite3.Error, ValueError, KeyError, TypeError, OverflowError) as e:
            logger.error(f"Error importing data: {e}")
            raise DatabaseError(f"Failed to import data: {e}") from e

    @staticmethod
    def _validate_import(projects: List[Dict], tasks: List[Dict], time_entries: List[Dict],
                         daily_notes: List[Dict], settings: Dict) -> None:
        """Check backup records before replacement."""
        def check_date(value: Any, where: str) -> None:
            if type(value) is date:
                return
            try:
                date.fromisoformat(value)
            except (TypeError, ValueError) as exc:
                raise DatabaseError(f"Invalid date in {where}") from exc

        def _parse_dt(value: Any, where: str) -> Optional[datetime]:
            if value is None:
                return None
            if isinstance(value, datetime):
                return value
            if isinstance(value, date):
                return datetime(value.year, value.month, value.day)
            try:
                return datetime.fromisoformat(str(value))
            except (ValueError, TypeError) as exc:
                raise DatabaseError(f"Invalid datetime in {where}: {value!r}") from exc

        def unique_ids(rows, table, kind):
            ids = set()
            for row in rows:
                key = row.get("id")
                if type(key) is not kind or (kind is str and not key.strip()) or key in ids:
                    raise DatabaseError(f"Invalid or duplicate {table} id")
                ids.add(key)
            return ids

        for key in ("language", "resend_api_key", "feedback_email", "color_scheme"):
            if key in settings:
                if not isinstance(settings[key], str):
                    raise DatabaseError(f"Invalid settings.{key}")
                settings[key].encode("utf-8")
        minutes = settings.get("default_estimated_minutes", 15)
        if type(minutes) is not int or minutes < 0:
            raise DatabaseError("Invalid settings.default_estimated_minutes")
        project_ids = unique_ids(projects, "project", str)
        task_ids = unique_ids(tasks, "task", int)
        unique_ids(time_entries, "time entry", int)
        from config import RecurrenceFrequency

        frequencies = tuple(f.value for f in RecurrenceFrequency)
        for t in tasks:
            if t.get("recurrence_frequency", "weeks") not in frequencies:
                raise DatabaseError("Invalid recurrence frequency")
            if t.get("project_id") is not None and t["project_id"] not in project_ids:
                raise DatabaseError("Unknown task project_id")
            for field in ("recurrence_weekdays", "reminder_weekdays"):
                days = t.get(field, [])
                if not isinstance(days, list) or any(type(day) is not int or not 0 <= day <= 6 for day in days):
                    raise DatabaseError(f"Invalid task {field}")
            series_id = t.get("series_id")
            if series_id is not None and (not isinstance(series_id, str) or not series_id.strip()):
                raise DatabaseError("Invalid recurrence series ID")
            month_day = t.get("recurrence_month_day")
            if month_day is not None and (type(month_day) is not int or not 1 <= month_day <= 31):
                raise DatabaseError("Invalid monthly recurrence day")
            for field in ("spent_seconds", "estimated_seconds", "initial_estimated_seconds",
                          "postponements", "points_time_baseline_seconds"):
                value = t.get(field)
                if value is not None and (type(value) is not int or value < 0):
                    raise DatabaseError(f"Invalid task {field}")
            for field in ("due_date", "recurrence_end_date"):
                if t.get(field) is not None:
                    check_date(t[field], f"task.{field}")
            _parse_dt(t.get("completed_at"), "task.completed_at")
            _parse_dt(t.get("created_at"), "task.created_at")
            _parse_dt(t.get("reading_since"), "task.reading_since")
        note_dates = set()
        for note in daily_notes:
            check_date(note.get("date"), "daily_note.date")
            day = note["date"]
            if isinstance(day, str):
                day = date.fromisoformat(day)
            if day in note_dates:
                raise DatabaseError("Duplicate daily note date")
            note_dates.add(day)
            _parse_dt(note.get("updated_at"), "daily_note.updated_at")
        if settings.get("account_created") is not None:
            check_date(settings["account_created"], "settings.account_created")
        for e in time_entries:
            if type(e.get("task_id")) is not int or e["task_id"] not in task_ids:
                raise DatabaseError(
                    f"Time entry {e.get('id')} references missing task {e.get('task_id')}"
                )
            start = _parse_dt(e.get("start_time"), "time_entry.start_time")
            if start is None:
                raise DatabaseError("Missing time_entry.start_time")
            end = _parse_dt(e.get("end_time"), "time_entry.end_time")
            _parse_dt(e.get("heartbeat_at"), "time_entry.heartbeat_at")
            # Require positive completed intervals for stats and exports.
            if end is not None and end <= start:
                raise DatabaseError(
                    f"Time entry {e.get('id')} has end <= start ({end} <= {start})"
                )

    async def compact_encrypted_storage(self) -> bool:
        """Purge pre-encryption pages and checkpoint their journal."""
        from services.auth import SETTING_FIELDS_MIGRATED, STORAGE_COMPACTED, STORAGE_MIGRATED

        try:
            async with await self._get_lock():
                conn = self._conn
                if conn is None:
                    return True
                rows = await conn.execute_fetchall(
                    "SELECT value FROM settings WHERE key=?", (SETTING_FIELDS_MIGRATED,)
                )
                if not rows or json.loads(rows[0][0]) != STORAGE_MIGRATED:
                    return True
                busy_timeout = (await conn.execute_fetchall("PRAGMA busy_timeout"))[0][0]
                try:
                    await conn.execute("PRAGMA busy_timeout=100")
                    if (await conn.execute_fetchall("PRAGMA wal_checkpoint(TRUNCATE)"))[0][0]:
                        return False
                    await conn.execute("VACUUM")
                    if (await conn.execute_fetchall("PRAGMA wal_checkpoint(TRUNCATE)"))[0][0]:
                        return False
                    await conn.execute("UPDATE settings SET value=? WHERE key=?",
                                       (json.dumps(STORAGE_COMPACTED), SETTING_FIELDS_MIGRATED))
                    await conn.commit()
                except BaseException:
                    await conn.rollback()
                    raise
                finally:
                    await conn.execute(f"PRAGMA busy_timeout={busy_timeout}")
                return True
        except (DatabaseError, OSError, sqlite3.Error, TypeError, ValueError) as exc:
            logger.warning("Encrypted database cleanup deferred: %s", exc)
            return False

    async def reencrypt_all_data(
        self, decrypt_fn, encrypt_fn, *, settings, expected_verifier, keep_encrypted=False
    ) -> None:
        """Migrate protected fields and credentials in one transaction."""
        from services.auth import SETTING_KEY_VERIFICATION
        from services.crypto import ENCRYPTED_PREFIX, ENCRYPTED_PREFIXES

        def transform(value, context):
            if value is None or value == "":
                return value
            if not isinstance(value, str):
                raise DatabaseError("Invalid protected field")
            if decrypt_fn is not None and value.startswith(ENCRYPTED_PREFIXES):
                bound = value.startswith(ENCRYPTED_PREFIX)
                plain = decrypt_fn(value, context if bound else None)
                if plain is None:
                    raise DatabaseError("Cannot decrypt a stored field")
                if keep_encrypted and bound:
                    return value
                value = plain
            return encrypt_fn(value, context) if encrypt_fn else value

        try:
            async with self._transaction() as conn:
                verifier = await conn.execute_fetchall(
                    "SELECT value FROM settings WHERE key=?", (SETTING_KEY_VERIFICATION,)
                )
                if (json.loads(verifier[0][0]) if verifier else None) != expected_verifier:
                    raise DatabaseError("Encryption settings changed during the operation")

                for table, primary_key, columns in (
                    ("tasks", "id", ("title", "notes")),
                    ("projects", "id", ("name",)),
                    ("daily_notes", "date", ("content",)),
                ):
                    rows = await conn.execute_fetchall(
                        f"SELECT {primary_key}, {', '.join(columns)} FROM {table}"
                    )
                    updates = []
                    for row in rows:
                        before = tuple(row[column] for column in columns)
                        after = tuple(transform(row[col], f"{table}.{col}:{row[primary_key]}") for col in columns)
                        if before != after:
                            updates.append((*after, row[primary_key]))
                    if updates:
                        assignments = ", ".join(f"{column}=?" for column in columns)
                        await conn.executemany(f"UPDATE {table} SET {assignments} WHERE {primary_key}=?", updates)

                rows = await conn.execute_fetchall(
                    "SELECT key,value FROM settings WHERE key IN (?,?) OR key GLOB 'remote_command:*'",
                    LOCAL_CREDENTIALS,
                )
                for key, raw in rows:
                    previous = json.loads(raw)
                    updated = transform(previous, f"settings.value:{key}")
                    if updated != previous:
                        await conn.execute("UPDATE settings SET value=? WHERE key=?", (json.dumps(updated), key))
                await conn.executemany(
                    "INSERT OR REPLACE INTO settings (key,value) VALUES (?,?)",
                    [(key, json.dumps(value)) for key, value in settings.items()],
                )
                if encrypt_fn:
                    self.remove_migration_backups()
        except (sqlite3.Error, ValueError, TypeError) as exc:
            raise DatabaseError("Failed to migrate encrypted data") from exc
