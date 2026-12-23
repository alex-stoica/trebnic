import json
import sqlite3
import logging
from datetime import date, datetime, timedelta
from typing import NamedTuple, Any, Dict, List, Optional, Tuple
from uuid import uuid4

from config import RecurrenceFrequency
from database.helpers import (
    DatabaseError,
    TaskEditConflict,
    LockedDataWriteError,
    LOCKED_PLACEHOLDER,
    require_write_key,
    _encrypt_field,
    _decrypt_field,
    _deserialize_task_row,
)

logger = logging.getLogger(__name__)


class DeletedTasks(NamedTuple):
    generation: int
    verifier: Optional[str]
    tasks: list[sqlite3.Row]
    entries: list[sqlite3.Row]


class TasksMixin:
    """Task CRUD operations mixin for the Database class."""

    async def save_task(self, t: Dict[str, Any], *, expected=None, append_note=None, postpone=False) -> int:
        try:
            async with self._transaction() as conn:
                previous = None
                values = t.copy()
                if t.get("id") is not None:
                    async with conn.execute("SELECT * FROM tasks WHERE id=?", (t["id"],)) as cur:
                        previous = await cur.fetchone()
                    if previous is None:
                        raise DatabaseError("Task no longer exists")
                    values = _deserialize_task_row(previous)
                    if postpone and values["reading_since"] and values["due_date"] is None:
                        t.update(values)
                        return t["id"]
                    for key, old in (expected or {}).items():
                        if values[key] != old and values[key] != t[key]:
                            raise TaskEditConflict("Task changed since editing began")
                    values.update((key, value) for key, value in t.items() if key != "created_at")
                    if (previous["due_date"] and values["due_date"] is None
                            and values["recurrent"] and not values["recurrence_from_completion"]):
                        raise DatabaseError("Clear recurrence before removing its due date")
                    if append_note is not None:
                        if values["notes"] == LOCKED_PLACEHOLDER:
                            raise LockedDataWriteError("Unlock the task before adding a note")
                        parts = [part for part in (values["notes"], append_note) if part]
                        values["notes"] = "\n\n".join(parts)
                task_id = await self._save_task(conn, values, previous)
            t.update(values)
            return task_id
        except (sqlite3.Error, ValueError, KeyError, TypeError) as e:
            raise DatabaseError(f"Failed to save task: {e}") from e

    async def _save_task(self, conn, t, previous) -> int:
        # Guard against saving locked placeholder data
        title = t.get("title", "")
        notes = t.get("notes", "")
        if title == LOCKED_PLACEHOLDER or notes == LOCKED_PLACEHOLDER:
            raise LockedDataWriteError(
                "Cannot save task with locked placeholder data. "
                "This would overwrite encrypted content. Unlock the app first."
            )

        weekdays = json.dumps(t.get("recurrence_weekdays", []))
        due_date = t["due_date"]
        if isinstance(due_date, date):
            due_date = due_date.isoformat()
        recurrence_end_date = t.get("recurrence_end_date")
        if isinstance(recurrence_end_date, date):
            recurrence_end_date = recurrence_end_date.isoformat()
        completed_at = t.get("completed_at")
        if isinstance(completed_at, datetime):
            completed_at = completed_at.isoformat()

        await require_write_key(conn)
        task_id = t.get("id")
        title = _encrypt_field(t["title"], f"tasks.title:{task_id}") if task_id is not None else ""
        notes = _encrypt_field(t.get("notes", ""), f"tasks.notes:{task_id}") if task_id is not None else ""
        series_id = previous["series_id"] if previous is not None else t.get("series_id")
        t["series_id"] = (series_id or uuid4().hex) if t.get("recurrent") else None
        month_day = t.get("recurrence_month_day")
        if not (t.get("recurrent") and t.get("recurrence_frequency") == "months"
                and due_date and not t.get("recurrence_from_completion")):
            month_day = None
        elif month_day is None or (previous is not None and due_date != previous["due_date"]
                                   and month_day == previous["recurrence_month_day"]):
            month_day = date.fromisoformat(due_date).day
        t["recurrence_month_day"] = month_day

        # Metadata values, in column order, EXCLUDING spent_seconds. spent_seconds is
        # canonical (sum of completed time entries) and is only ever written by the
        # recompute helpers / migration — never by a metadata save, so a stale
        # in-memory value cannot clobber the cache. See database/records.py.
        meta = (
            title,
            t["estimated_seconds"],
            t["project_id"],
            due_date,
            t.get("is_done", 0),
            t.get("recurrent", 0),
            t.get("recurrence_interval", 1),
            t.get("recurrence_frequency", RecurrenceFrequency.WEEKS.value),
            weekdays,
            notes,
            t.get("sort_order", 0),
            t.get("recurrence_end_type", "never"),
            recurrence_end_date,
            t.get("recurrence_from_completion", 0),
            t.get("is_draft", 0),
            completed_at,
            t.get("reminder_time"),
            json.dumps(t.get("reminder_weekdays", [])),
            t.get("reading_since"),
            t["series_id"],
            month_day,
        )
        baseline = previous["initial_estimated_seconds"] if previous else None
        count = previous["postponements"] if previous else 0
        if previous and baseline is not None and baseline > 0 and not previous["is_done"] and not previous["is_draft"]:
            old_due = previous["due_date"]
            converted_to_reading = not previous["reading_since"] and t.get("reading_since") and due_date is None
            if old_due and (due_date is None or due_date > old_due) and not converted_to_reading:
                count += 1
        if baseline is None and not t.get("is_draft"):
            if t["estimated_seconds"] > 0 or t.get("is_done"):
                baseline = max(0, t["estimated_seconds"])
        failed = int(bool(t.get("is_failed")) and bool(t.get("is_done")))
        if t.get("id") is None:
            # INSERT sets spent_seconds for the brand-new row (0/known).
            created_at = datetime.now()
            cursor = await conn.execute(
                "INSERT INTO tasks "
                "(title,estimated_seconds,project_id,"
                "due_date,is_done,recurrent,recurrence_interval,recurrence_frequency,"
                "recurrence_weekdays,notes,sort_order,recurrence_end_type,"
                "recurrence_end_date,recurrence_from_completion,is_draft,completed_at,"
                "reminder_time,reminder_weekdays,reading_since,series_id,recurrence_month_day,spent_seconds,created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                meta + (t.get("spent_seconds", 0), created_at.isoformat())
            )
            task_id = cursor.lastrowid
            await conn.execute(
                "UPDATE tasks SET title=?,notes=?,initial_estimated_seconds=?,postponements=?,is_failed=? WHERE id=?",
                (_encrypt_field(t["title"], f"tasks.title:{task_id}"),
                 _encrypt_field(t.get("notes", ""), f"tasks.notes:{task_id}"), baseline, count, failed, task_id))
            t.update(initial_estimated_seconds=baseline, postponements=count, is_failed=failed, created_at=created_at)
            return cursor.lastrowid
        await conn.execute(
            "UPDATE tasks SET title=?,estimated_seconds=?,"
            "project_id=?,due_date=?,is_done=?,recurrent=?,recurrence_interval=?,"
            "recurrence_frequency=?,recurrence_weekdays=?,notes=?,sort_order=?,"
            "recurrence_end_type=?,recurrence_end_date=?,recurrence_from_completion=?,"
            "is_draft=?,completed_at=?,reminder_time=?,reminder_weekdays=?,reading_since=?,series_id=?,"
            "recurrence_month_day=? WHERE id=?",
            meta + (t["id"],)
        )
        await conn.execute("UPDATE tasks SET initial_estimated_seconds=?,postponements=?,is_failed=? WHERE id=?",
                           (baseline, count, failed, t["id"]))
        t.update(initial_estimated_seconds=baseline, postponements=count, is_failed=failed)
        return t["id"]

    async def complete_task_and_continue(self, task_id, completed_at, failed, next_occurrence):
        try:
            async with self._transaction() as conn:
                async with conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)) as cur:
                    previous = await cur.fetchone()
                completed = _deserialize_task_row(previous) if previous else None
                successor = None
                if completed is not None and not completed["is_done"]:
                    successor = await self._finish_occurrence(conn, completed, previous, completed_at, failed, next_occurrence)
            return completed, successor
        except (sqlite3.Error, ValueError, KeyError, TypeError) as e:
            raise DatabaseError(f"Failed to complete task: {e}") from e

    async def _finish_occurrence(self, conn, completed, previous, completed_at, failed, next_occurrence):
        successor = None
        completed.update(is_done=1, completed_at=completed_at, is_failed=int(failed))
        await self._save_task(conn, completed, previous)
        candidate = next_occurrence(completed)
        if candidate is not None:
            async with conn.execute(
                "SELECT 1 FROM tasks WHERE series_id=? AND due_date=? AND id<>? LIMIT 1",
                (completed["series_id"], candidate["due_date"].isoformat(), completed["id"]),
            ) as cur:
                exists = await cur.fetchone()
            if not exists:
                candidate["id"] = await self._save_task(conn, candidate, None)
                successor = candidate
        return successor

    async def get_reading_suggestion(self):
        async with self._get_connection() as conn:
            async with conn.execute(
                "SELECT id,title,reading_since FROM tasks WHERE reading_since IS NOT NULL "
                "AND is_done=0 AND is_draft=0 ORDER BY reading_since,id LIMIT 1"
            ) as cursor:
                book = await cursor.fetchone()
            if book is None:
                return None
            async with conn.execute(
                "SELECT MAX(e.end_time), MAX(e.end_time IS NULL) FROM time_entries e "
                "JOIN tasks t ON t.id=e.task_id WHERE t.reading_since IS NOT NULL"
            ) as cursor:
                last_session, running = await cursor.fetchone()
            if running:
                return None
            dates = [datetime.fromisoformat(stamp).astimezone().replace(tzinfo=None)
                     for stamp in (book["reading_since"], last_session) if stamp]
            return book["id"], _decrypt_field(book["title"], f"tasks.title:{book['id']}"), max(dates)

    async def delete_with_undo(self, task_id, series_id=None):
        async with self.atomic() as conn:
            await require_write_key(conn)
            verifier = await self.get_setting("encryption_key_hash")
            if series_id:
                rows = await conn.execute_fetchall("SELECT * FROM tasks WHERE series_id=?", (series_id,))
            else:
                rows = await conn.execute_fetchall("SELECT * FROM tasks WHERE id=?", (task_id,))
            if not any(row["id"] == task_id for row in rows):
                raise DatabaseError("Task changed")
            entries = []
            for row in rows:
                entries.extend(await conn.execute_fetchall("SELECT * FROM time_entries WHERE task_id=?", (row["id"],)))
                await self.delete_task(row["id"])
            return DeletedTasks(self.data_generation, verifier, rows, entries)

    async def restore_deleted(self, snapshot: DeletedTasks):
        generation, verifier, tasks, entries = snapshot
        try:
            async with self.guard_generation(generation), self.atomic() as conn:
                await require_write_key(conn)
                if await self.get_setting("encryption_key_hash") != verifier:
                    raise DatabaseError("Encryption changed")
                for row in tasks:
                    if row["project_id"] and not await conn.execute_fetchall(
                        "SELECT 1 FROM projects WHERE id=?", (row["project_id"],)
                    ):
                        raise DatabaseError("Project changed")
                    if row["series_id"] and not row["is_done"] and await conn.execute_fetchall(
                        "SELECT 1 FROM tasks WHERE series_id=? AND is_done=0", (row["series_id"],)
                    ):
                        raise DatabaseError("Series changed")
                for table, rows in (("tasks", tasks), ("time_entries", entries)):
                    if rows:
                        placeholders = ",".join("?" * len(rows[0]))
                        await conn.executemany(f"INSERT INTO {table} VALUES ({placeholders})", rows)
        except sqlite3.Error as exc:
            raise DatabaseError("Cannot restore deleted task") from exc

    async def delete_task(self, task_id: int) -> None:
        try:
            async with self._transaction() as conn:
                await conn.execute("DELETE FROM time_entries WHERE task_id=?", (task_id,))
                await conn.execute("DELETE FROM tasks WHERE id=?", (task_id,))
        except (sqlite3.Error, ValueError, KeyError, TypeError) as e:
            logger.error(f"Error deleting task {task_id}: {e}")
            raise DatabaseError(f"Failed to delete task: {e}") from e

    async def recurring_task_ids(self, series_id: str) -> set[int]:
        async with self._get_connection() as conn:
            async with conn.execute("SELECT id FROM tasks WHERE series_id=?", (series_id,)) as cur:
                return {row["id"] async for row in cur}

    async def delete_recurring_series(self, task_id: int, series_id: str) -> int:
        """Delete the selected occurrence's series and time entries."""
        try:
            async with self._transaction() as conn:
                async with conn.execute("SELECT series_id FROM tasks WHERE id=?", (task_id,)) as cur:
                    selected = await cur.fetchone()
                count = 0
                if selected is not None and selected["series_id"] == series_id:
                    await conn.execute("DELETE FROM time_entries WHERE task_id IN "
                                       "(SELECT id FROM tasks WHERE series_id=?)", (series_id,))
                    cur = await conn.execute("DELETE FROM tasks WHERE series_id=?", (series_id,))
                    count = cur.rowcount
            return count
        except (sqlite3.Error, ValueError, KeyError, TypeError) as e:
            raise DatabaseError(f"Failed to delete recurring tasks: {e}") from e

    async def get_max_sort_order(self) -> int:
        """Highest sort_order across all tasks, or -1 if there are none.

        Used so a new task lands LAST. (The old limit=1 query returned the lowest
        order because rows are sorted ascending.)
        """
        try:
            async with self._get_connection() as conn:
                async with conn.execute("SELECT COALESCE(MAX(sort_order), -1) FROM tasks") as cursor:
                    row = await cursor.fetchone()
                    return int(row[0]) if row and row[0] is not None else -1
        except (sqlite3.Error, ValueError, KeyError, TypeError) as e:
            logger.error(f"Error getting max sort_order: {e}")
            raise DatabaseError(f"Failed to get max sort_order: {e}") from e

    async def update_task_sort_orders(self, task_orders: List[tuple]) -> None:
        """Update sort_order for multiple tasks in a single transaction."""
        if not task_orders:
            return
        try:
            async with self._get_connection() as conn:
                await conn.executemany(
                    "UPDATE tasks SET sort_order = ? WHERE id = ?",
                    [(order, task_id) for task_id, order in task_orders]
                )
                await conn.commit()
        except (sqlite3.Error, ValueError, KeyError, TypeError) as e:
            logger.error(f"Error updating task sort orders: {e}")
            raise DatabaseError(f"Failed to update task sort orders: {e}") from e

    async def load_tasks(self) -> List[Dict[str, Any]]:
        try:
            async with self._get_connection() as conn:
                async with conn.execute("SELECT * FROM tasks ORDER BY sort_order, id") as cursor:
                    return [_deserialize_task_row(r) async for r in cursor]
        except (sqlite3.Error, ValueError, KeyError, TypeError) as e:
            logger.error(f"Error loading tasks: {e}")
            raise DatabaseError(f"Failed to load tasks: {e}") from e

    async def load_task_by_id(self, task_id: int) -> Optional[Dict[str, Any]]:
        """Load a single task by ID. Returns None if not found."""
        try:
            async with self._get_connection() as conn:
                async with conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)) as cursor:
                    row = await cursor.fetchone()
                    return _deserialize_task_row(row) if row else None
        except (sqlite3.Error, ValueError, KeyError, TypeError) as e:
            logger.error(f"Error loading task by id: {e}")
            raise DatabaseError(f"Failed to load task {task_id}: {e}") from e

    async def load_tasks_filtered(
        self,
        is_done: Optional[bool] = None,
        due_date_lte: Optional[date] = None,
        due_date_gt: Optional[date] = None,
        due_date_eq: Optional[date] = None,
        due_date_is_null: Optional[bool] = None,
        completed_on: Optional[date] = None,
        project_ids: Optional[List[str]] = None,
        limit: Optional[int] = None,
        is_draft: Optional[bool] = False,
        unassigned_only: bool = False,
        due_date_gte: Optional[date] = None,
        calendar_range: Optional[tuple[date, date]] = None,
        with_reminder: bool = False,
        page_offset: int | None = None,
    ) -> List[Dict[str, Any]] | tuple[List[Dict[str, Any]], int]:
        """Load tasks with SQL-level filtering for efficient queries.

        completed_on: tasks completed on this calendar day. Uses an index-friendly
        half-open range on completed_at; legacy rows with NULL completed_at fall
        back to due_date == that day so pre-upgrade data still appears.
        """
        try:
            conditions = []
            params: List[Any] = []

            if is_done is not None:
                conditions.append("is_done = ?")
                params.append(1 if is_done else 0)

            if is_draft is not None:
                conditions.append("is_draft = ?")
                params.append(1 if is_draft else 0)

            if due_date_lte is not None:
                conditions.append("due_date IS NOT NULL AND due_date <= ?")
                params.append(due_date_lte.isoformat())

            if due_date_gte is not None:
                conditions.append("due_date >= ?")
                params.append(due_date_gte.isoformat())

            if due_date_gt is not None:
                conditions.append("due_date IS NOT NULL AND due_date > ?")
                params.append(due_date_gt.isoformat())

            if due_date_eq is not None:
                conditions.append("due_date = ?")
                params.append(due_date_eq.isoformat())

            if due_date_is_null is True:
                conditions.append("due_date IS NULL")

            if with_reminder:
                conditions.append("reminder_time IS NOT NULL AND reminder_time != ''")

            if calendar_range is not None:
                start, end = calendar_range
                low = start.isoformat()
                high = (end + timedelta(days=1)).isoformat()
                conditions.append(
                    "((is_done = 0 AND due_date >= ? AND due_date < ?) "
                    "OR (is_done = 1 AND completed_at IS NULL AND due_date >= ? AND due_date < ?) "
                    "OR (is_done = 1 AND completed_at >= ? AND completed_at < ?))"
                )
                params.extend((low, high) * 3)

            if completed_on is not None:
                day_start = datetime.combine(completed_on, datetime.min.time()).isoformat()
                next_day = datetime.combine(
                    completed_on + timedelta(days=1), datetime.min.time()
                ).isoformat()
                if is_done is True:
                    conditions.append(
                        "id IN (SELECT id FROM tasks WHERE is_done=1 AND completed_at >= ? AND completed_at < ? "
                        "UNION ALL SELECT id FROM tasks WHERE is_done=1 AND completed_at IS NULL AND due_date = ?)"
                    )
                else:
                    conditions.append(
                        "((completed_at >= ? AND completed_at < ?) OR (completed_at IS NULL AND due_date = ?))"
                    )
                params.extend([day_start, next_day, completed_on.isoformat()])

            if unassigned_only:
                conditions.append("(project_id IS NULL OR project_id = '')")
            if project_ids is not None and len(project_ids) > 0:
                placeholders = ",".join("?" * len(project_ids))
                conditions.append(f"project_id IN ({placeholders})")
                params.extend(project_ids)

            where_clause = " AND ".join(conditions) if conditions else "1=1"
            if page_offset is not None:
                if limit is None or limit < 1 or page_offset < 0:
                    raise ValueError("Invalid task page")
                query = f"""
                    WITH matching AS (SELECT id, sort_order FROM tasks WHERE {where_clause}),
                    page AS (SELECT id FROM matching ORDER BY sort_order, id LIMIT ? OFFSET ?)
                    SELECT t.*, totals.total
                    FROM (SELECT count(*) AS total FROM matching) AS totals
                    LEFT JOIN page ON 1
                    LEFT JOIN tasks t ON t.id = page.id
                    ORDER BY t.sort_order, t.id
                """
                async with self._get_connection() as conn:
                    rows = await conn.execute_fetchall(query, (*params, limit, page_offset))
                return [_deserialize_task_row(r) for r in rows if r["id"] is not None], rows[0]["total"]

            order = "COALESCE(completed_at, due_date, created_at) DESC, id DESC" if is_done else "sort_order, id"
            query = f"SELECT * FROM tasks WHERE {where_clause} ORDER BY {order}"

            if limit is not None:
                query += " LIMIT ?"
                params.append(limit)

            async with self._get_connection() as conn:
                async with conn.execute(query, tuple(params)) as cursor:
                    return [_deserialize_task_row(r) async for r in cursor]
        except (sqlite3.Error, ValueError, KeyError, TypeError) as e:
            logger.error(f"Error loading filtered tasks: {e}")
            raise DatabaseError(f"Failed to load filtered tasks: {e}") from e

    async def load_all_encrypted_data_raw(self) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Load all tasks and projects with encrypted fields as-is (no decryption)."""
        try:
            async with self._get_connection() as conn:
                async with conn.execute("SELECT id, title, notes FROM tasks") as cursor:
                    tasks = [dict(r) async for r in cursor]

                async with conn.execute("SELECT id, name FROM projects") as cursor:
                    projects = [dict(r) async for r in cursor]

                return tasks, projects
        except (sqlite3.Error, ValueError, KeyError, TypeError) as e:
            logger.error(f"Error loading encrypted data: {e}")
            raise DatabaseError(f"Failed to load encrypted data: {e}") from e
