from project_colors import reconcile_colors
import json
import sqlite3
import logging
from datetime import date, datetime
from uuid import uuid4
from typing import Any, Callable, Dict, List, Optional, Tuple

from database.helpers import (
    DATA_GENERATION_SETTING,
    DatabaseError,
    _encrypt_field,
    _is_encrypted,
)

logger = logging.getLogger(__name__)

class DataOpsMixin:
    """Seed, clear, import/export, and re-encryption operations mixin."""

    async def export_all(self) -> Dict[str, Any]:
        """Export all data as a dict suitable for JSON serialization."""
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
                    "is_draft, completed_at, reminder_time, reminder_weekdays, initial_estimated_seconds, postponements, is_failed, points_time_baseline_seconds, points_excluded, series_id "
                    "FROM tasks"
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
                async with conn.execute("SELECT key, value FROM settings") as cur:
                    for r in await cur.fetchall():
                        if r["key"] != DATA_GENERATION_SETTING:
                            settings[r["key"]] = json.loads(r["value"])

                return {
                    "export_date": datetime.now().isoformat(),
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

    @staticmethod
    async def _clear_dataset(conn):
        for table in ("notification_actions", "time_entries", "tasks", "projects", "daily_notes", "settings"):
            await conn.execute(f"DELETE FROM {table}")

    async def clear_all(self) -> None:
        try:
            async with self.generation_lock, self._transaction(replace_data=True) as conn:
                await self._clear_dataset(conn)
        except (sqlite3.Error, ValueError, KeyError, TypeError) as e:
            logger.error(f"Error clearing database: {e}")
            raise DatabaseError(f"Failed to clear database: {e}") from e

    async def import_all(
        self,
        projects: List[Dict],
        tasks: List[Dict],
        time_entries: List[Dict],
        daily_notes: List[Dict],
        settings: Dict[str, Any],
    ) -> None:
        """Atomically import a full dataset, replacing all existing data.

        Uses explicit IDs for tasks and time entries to preserve foreign-key
        relationships across export/import cycles.
        """
        self._validate_import(tasks, time_entries)
        try:
            async with self.generation_lock, self._transaction(replace_data=True) as conn:
                await self._clear_dataset(conn)
                projects = [dict(p) for p in projects]
                reconcile_colors(projects)
                # Projects (string IDs, use save_project logic inline)
                for p in projects:
                    name = _encrypt_field(p["name"])
                    await conn.execute(
                        "INSERT OR REPLACE INTO projects (id, name, icon, color) VALUES (?, ?, ?, ?)",
                        (p["id"], name, p.get("icon", ""), p.get("color", "")),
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
                    title = _encrypt_field(t["title"])
                    notes = _encrypt_field(t.get("notes", ""))
                    completed_at = t.get("completed_at")
                    if isinstance(completed_at, (date, datetime)):
                        completed_at = completed_at.isoformat()
                    await conn.execute(
                        "INSERT INTO tasks "
                        "(id,title,spent_seconds,estimated_seconds,project_id,"
                        "due_date,is_done,recurrent,recurrence_interval,recurrence_frequency,"
                        "recurrence_weekdays,notes,sort_order,recurrence_end_type,"
                        "recurrence_end_date,recurrence_from_completion,is_draft,completed_at,reminder_time,reminder_weekdays,series_id) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            t["id"], title, t.get("spent_seconds", 0),
                            t.get("estimated_seconds", 0), t.get("project_id"),
                            due, t.get("is_done", 0), t.get("recurrent", 0),
                            t.get("recurrence_interval", 1),
                            t.get("recurrence_frequency", "weeks"),
                            weekdays, notes, t.get("sort_order", 0),
                            t.get("recurrence_end_type", "never"), rec_end,
                            t.get("recurrence_from_completion", 0),
                            t.get("is_draft", 0), completed_at,
                            t.get("reminder_time"), json.dumps(t.get("reminder_weekdays", [])),
                            (t.get("series_id") or uuid4().hex) if t.get("recurrent") else None,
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
                    content = _encrypt_field(n.get("content", ""))
                    updated_at = n.get("updated_at") or datetime.now().isoformat()
                    await conn.execute(
                        "INSERT OR REPLACE INTO daily_notes (date, content, updated_at) VALUES (?, ?, ?)",
                        (note_date, content, updated_at),
                    )

                # Settings (allow-listed keys only)
                for key, value in settings.items():
                    await conn.execute(
                        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                        (key, json.dumps(value)),
                    )

                # spent_seconds is canonical: reconcile from imported entries. This
                # preserves entry-less legacy spent (synthesizes a backing entry)
                # instead of zeroing it, matching the schema-migration behavior.
                await self._reconcile_spent_seconds(conn)
        except (sqlite3.Error, ValueError, KeyError, TypeError) as e:
            logger.error(f"Error importing data: {e}")
            raise DatabaseError(f"Failed to import data: {e}") from e

    @staticmethod
    def _validate_import(tasks: List[Dict], time_entries: List[Dict]) -> None:
        """Validate references and datetime shapes BEFORE the destructive replace.

        A malformed backup must be rejected up front, never half-applied after the
        existing data has already been deleted.
        """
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

        task_ids = set()
        for t in tasks:
            if t.get("id") is None:
                raise DatabaseError("Task without id in import data")
            task_ids.add(t["id"])
            series_id = t.get("series_id")
            if series_id is not None and (not isinstance(series_id, str) or not series_id.strip()):
                raise DatabaseError("Invalid recurrence series ID")
            for field in ("initial_estimated_seconds", "postponements", "points_time_baseline_seconds"):
                value = t.get(field)
                if value is not None and (type(value) is not int or value < 0):
                    raise DatabaseError(f"Invalid task {field}")
            _parse_dt(t.get("completed_at"), "task.completed_at")
        for e in time_entries:
            if e.get("id") is None:
                raise DatabaseError("Time entry without id in import data")
            if e.get("task_id") not in task_ids:
                raise DatabaseError(
                    f"Time entry {e.get('id')} references missing task {e.get('task_id')}"
                )
            start = _parse_dt(e.get("start_time"), "time_entry.start_time")
            end = _parse_dt(e.get("end_time"), "time_entry.end_time")
            _parse_dt(e.get("heartbeat_at"), "time_entry.heartbeat_at")
            # Completed entries must have a positive interval; running entries (no
            # end) are allowed. Invalid spans would distort stats/exports later.
            if start is not None and end is not None and end <= start:
                raise DatabaseError(
                    f"Time entry {e.get('id')} has end <= start ({end} <= {start})"
                )

    async def reencrypt_all_data(
        self,
        decrypt_fn: Callable[[str], Optional[str]],
        encrypt_fn: Callable[[str], str]
    ) -> Tuple[int, int]:
        """Re-encrypt all sensitive fields with a new key.

        This is used during password change to migrate data from old key to new key.

        Args:
            decrypt_fn: Function to decrypt with OLD key (value) -> plaintext
            encrypt_fn: Function to encrypt with NEW key (plaintext) -> encrypted

        Returns:
            Tuple of (tasks_updated, projects_updated) counts.
        """
        async with self._get_connection() as conn:
            try:
                tasks_updated = 0
                projects_updated = 0

                # Re-encrypt task titles and notes
                async with conn.execute("SELECT id, title, notes FROM tasks") as cursor:
                    tasks = [dict(r) async for r in cursor]

                for task in tasks:
                    old_title = task.get("title", "")
                    old_notes = task.get("notes", "")
                    new_title = old_title
                    new_notes = old_notes

                    if old_title and _is_encrypted(old_title):
                        decrypted_title = decrypt_fn(old_title)
                        if decrypted_title is not None:
                            new_title = encrypt_fn(decrypted_title)

                    if old_notes and _is_encrypted(old_notes):
                        decrypted_notes = decrypt_fn(old_notes)
                        if decrypted_notes is not None:
                            new_notes = encrypt_fn(decrypted_notes)

                    if new_title != old_title or new_notes != old_notes:
                        await conn.execute(
                            "UPDATE tasks SET title = ?, notes = ? WHERE id = ?",
                            (new_title, new_notes, task["id"])
                        )
                        tasks_updated += 1

                # Re-encrypt project names
                async with conn.execute("SELECT id, name FROM projects") as cursor:
                    projects = [dict(r) async for r in cursor]

                for project in projects:
                    old_name = project.get("name", "")
                    new_name = old_name

                    if old_name and _is_encrypted(old_name):
                        decrypted_name = decrypt_fn(old_name)
                        if decrypted_name is not None:
                            new_name = encrypt_fn(decrypted_name)

                    if new_name != old_name:
                        await conn.execute(
                            "UPDATE projects SET name = ? WHERE id = ?",
                            (new_name, project["id"])
                        )
                        projects_updated += 1

                # Re-encrypt daily notes
                async with conn.execute("SELECT date, content FROM daily_notes") as cursor:
                    notes = [dict(r) async for r in cursor]

                for note in notes:
                    old_content = note.get("content", "")
                    new_content = old_content

                    if old_content and _is_encrypted(old_content):
                        decrypted = decrypt_fn(old_content)
                        if decrypted is not None:
                            new_content = encrypt_fn(decrypted)

                    if new_content != old_content:
                        await conn.execute(
                            "UPDATE daily_notes SET content = ? WHERE date = ?",
                            (new_content, note["date"])
                        )

                await conn.commit()
                return tasks_updated, projects_updated

            except (sqlite3.Error, ValueError, KeyError, TypeError) as e:
                await conn.rollback()
                logger.error(f"Error re-encrypting data: {e}")
                raise DatabaseError(f"Failed to re-encrypt data: {e}") from e
