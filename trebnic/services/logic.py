import asyncio
import concurrent.futures
import logging
import hashlib
import os
from contextlib import asynccontextmanager, nullcontext
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Tuple, Optional

try:
    from credentials import RESEND_API_KEY as _CRED_API_KEY, FEEDBACK_EMAIL as _CRED_EMAIL
except ImportError:
    _CRED_API_KEY = ""
    _CRED_EMAIL = ""

from config import NavItem, TaskFilter, RecurrenceFrequency, normalize_color_scheme
from database import db, DatabaseError
from events import AppEvent, event_bus
from i18n import set_language
from models.entities import AppState, Task, Project, TimeEntry
from registry import registry, Services
from services.recurrence import RecurrenceRule, calculate_next_recurrence, calculate_next_recurrence_from_date, set_initial_recurrence_date
from services.state_manager import StateManager
from services.settings_service import SettingsService
from services.time_entry_service import TimeEntryService


def safe_parse_time(value: str, default: str) -> time:
    """Parse a time string, falling back to default on malformed input."""
    try:
        return time.fromisoformat(value)
    except (ValueError, TypeError):
        return time.fromisoformat(default)

logger = logging.getLogger(__name__)


class TaskService:
    """Service for task operations.

    This service handles only task CRUD operations. Other domain operations
    are handled by their respective services:
    - ProjectService: project CRUD
    - TimeEntryService: time entry CRUD
    - SettingsService: app settings

    All data operations are async. Use page.run_task() or await for async calls.
    """

    def __init__(self, state: AppState, page: Optional[Any] = None,
                 state_manager: Optional[StateManager] = None) -> None:
        self.state = state
        self._page = page
        self._sm = state_manager
        self.before_reset = None

    def set_page(self, page: Any) -> None:
        """Set the Flet page for async task scheduling."""
        self._page = page

    @staticmethod
    async def _seed_email_config() -> None:
        """Seed email config into DB. Env var takes priority; fallback for mobile.

        Replaces revoked keys automatically so users don't get stuck with dead keys.
        Called from both load_state_async() and reset().
        """
        _REVOKED_KEY_HASHES = {
            "b3bbc58fb13c858c4c2324751535efe5c65b8c5c85f5bfce3813d71b641fb9cf",
            "2701cbb77fe832a5a46693c808b53c91a581ce2d5ffeb6ae46aa5eeb6b51070f",
        }
        current_key = await db.feedback_key()
        if current_key is None:
            return
        if not current_key or hashlib.sha256(current_key.encode()).hexdigest() in _REVOKED_KEY_HASHES:
            env_key = os.getenv("RESEND_API_KEY", "")
            # Priority: env var (if not revoked) > credentials.py > empty
            api_key = env_key if env_key and hashlib.sha256(env_key.encode()).hexdigest() not in _REVOKED_KEY_HASHES else _CRED_API_KEY
            if api_key:
                await db.set_setting("resend_api_key", api_key)
        if not await db.get_setting("feedback_email"):
            email = os.getenv("FEEDBACK_EMAIL", "") or _CRED_EMAIL
            if email:
                await db.set_setting("feedback_email", email)

    @staticmethod
    async def load_state_async(*, include_tasks: bool = True) -> AppState:
        """Load application state from database."""
        state = AppState()

        # Initialize database schema
        await db.init_db()

        # An existing account may intentionally have no projects.
        account_created = await db.get_setting("account_created", None)
        if not account_created and await db.is_empty():
            await db.seed_default_data()

        for p_dict in await db.load_projects():
            state.projects.append(Project.from_dict(p_dict))

        state.history_loaded = include_tasks
        if include_tasks:
            state.tasks, state.done_tasks = await TaskService._read_history()

        state.default_estimated_minutes = await db.get_setting("default_estimated_minutes", 15)
        state.language = await db.get_setting("language", "en")
        set_language(state.language)
        state.color_scheme = normalize_color_scheme(await db.get_setting("color_scheme"))

        # Notification settings
        state.notifications_enabled = await db.get_setting("notifications_enabled", False)
        state.notify_timer_complete = await db.get_setting("notify_timer_complete", True)
        await SettingsService.load_quiet_hours(state)
        state.daily_digest_enabled = await db.get_setting("daily_digest_enabled", True)
        digest_time_str = await db.get_setting("daily_digest_time", "08:00")
        state.daily_digest_time = safe_parse_time(digest_time_str, "08:00")
        state.evening_preview_enabled = await db.get_setting("evening_preview_enabled", False)
        preview_time_str = await db.get_setting("evening_preview_time", "20:00")
        state.evening_preview_time = safe_parse_time(preview_time_str, "20:00")
        state.overdue_nudge_enabled = await db.get_setting("overdue_nudge_enabled", True)
        nudge_time_str = await db.get_setting("overdue_nudge_time", "14:00")
        state.overdue_nudge_time = safe_parse_time(nudge_time_str, "14:00")
        state.task_nudges_enabled = await db.get_setting("task_nudges_enabled", True)
        state.reading_suggestions_enabled = await db.get_setting("reading_suggestions_enabled", True)
        task_nudge_time_str = await db.get_setting("task_nudge_time", "09:00")
        state.task_nudge_time = safe_parse_time(task_nudge_time_str, "09:00")

        if account_created:
            state.account_created = date.fromisoformat(account_created)
        else:
            state.account_created = date.today()
            await db.set_setting("account_created", date.today().isoformat())

        await TaskService._seed_email_config()

        # Check for incomplete time entry (timer was running when app closed)
        incomplete_entry = await db.load_incomplete_time_entry()
        if incomplete_entry:
            state.recovered_timer_entry = TimeEntry.from_dict(incomplete_entry)
            if not include_tasks:
                row = await db.load_task_by_id(state.recovered_timer_entry.task_id)
                if row and not row["is_done"] and not row.get("is_draft"):
                    state.tasks.append(Task.from_dict(row))

        return state

    @staticmethod
    def load_state() -> AppState:
        """Sync load for initial app startup."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop is not None:
            # Already in an async context - create task and run
            with concurrent.futures.ThreadPoolExecutor() as executor:
                future = executor.submit(asyncio.run, TaskService.load_state_async())
                return future.result()
        else:
            return asyncio.run(TaskService.load_state_async())

    @staticmethod
    def create_empty_state() -> AppState:
        """Create an empty state without loading from database."""
        return AppState()

    async def reload_state_async(self) -> None:
        """Reload state from database asynchronously.

        This is useful after encryption unlock when decrypted data becomes available.
        Reloads decrypted projects and loaded history.

        Emits REFRESH_UI event to notify UI components to rebuild with fresh data.
        """
        new_state = await TaskService.load_state_async(include_tasks=self.state.history_loaded)

        # Update the existing state object in place to preserve references.
        self._sm.replace_all(new_state.tasks, new_state.done_tasks, new_state.projects)
        self._copy_loaded_settings(new_state)

        # Notify UI to rebuild via registry
        event_bus = registry.get(Services.EVENT_BUS)
        if event_bus:
            event_bus.emit(AppEvent.REFRESH_UI)

    def _copy_loaded_settings(self, new_state: AppState) -> None:
        """Copy non-list state loaded from the DB into the live AppState object."""
        self.state.default_estimated_minutes = new_state.default_estimated_minutes
        self.state.reading_suggestions_enabled = new_state.reading_suggestions_enabled
        self.state.language = new_state.language
        set_language(new_state.language)
        self.state.color_scheme = new_state.color_scheme
        self.state.notifications_enabled = new_state.notifications_enabled
        self.state.notify_timer_complete = new_state.notify_timer_complete
        self.state.daily_digest_enabled = new_state.daily_digest_enabled
        self.state.daily_digest_time = new_state.daily_digest_time
        self.state.evening_preview_enabled = new_state.evening_preview_enabled
        self.state.evening_preview_time = new_state.evening_preview_time
        self.state.overdue_nudge_enabled = new_state.overdue_nudge_enabled
        self.state.overdue_nudge_time = new_state.overdue_nudge_time
        self.state.task_nudges_enabled = new_state.task_nudges_enabled
        self.state.task_nudge_time = new_state.task_nudge_time
        self.state.account_created = new_state.account_created
        self.state.quiet_hours_start = new_state.quiet_hours_start
        self.state.quiet_hours_enabled = new_state.quiet_hours_enabled
        self.state.quiet_hours_end = new_state.quiet_hours_end
        self.state.recovered_timer_entry = new_state.recovered_timer_entry

    def reload_state(self) -> None:
        """Reload state from database (sync wrapper).

        This is useful after encryption unlock when decrypted data becomes available.
        Reloads decrypted projects and loaded history.

        Prefer reload_state_async() when in an async context to avoid event loop conflicts.
        """
        if self._page is not None:
            # Use the page's event loop - safer than asyncio.run()
            future = asyncio.run_coroutine_threadsafe(
                self.reload_state_async(),
                self._page.loop
            )
            future.result(timeout=30.0)
        else:
            # Fallback for testing or early init
            new_state = TaskService.load_state()

            self._sm.replace_all(new_state.tasks, new_state.done_tasks, new_state.projects)
            self._copy_loaded_settings(new_state)

            event_bus = registry.get(Services.EVENT_BUS)
            if event_bus:
                event_bus.emit(AppEvent.REFRESH_UI)

    async def add_task(
        self,
        title: str,
        project_id: Optional[str] = None,
        estimated_seconds: int = 0,
        due_date: Optional[date] = None,
        recurrence: Optional[RecurrenceRule] = None,
    ) -> Task:
        """Add a new task.

        Args:
            title: Task title.
            project_id: Optional project ID to assign the task to.
            estimated_seconds: Estimated seconds; zero means not estimated.
            due_date: Optional due date. Caller should determine appropriate date
                      based on context (e.g., UI navigation state).

        UI should call refresh() after this.
        """
        # New task goes last: use the real MAX(sort_order), not the lowest row.
        max_order = await db.get_max_sort_order()

        task = Task(
            title=title,
            project_id=project_id,
            estimated_seconds=estimated_seconds,
            spent_seconds=0,
            due_date=due_date,
            sort_order=max_order + 1
        )
        if recurrence is not None:
            task = recurrence.apply(task)
        await self.persist_task(task)
        return task

    def _sync_task(self, task, row):
        fresh = Task.from_dict(row)
        current = self.state.get_task_by_id(task.id)
        task.__dict__.update(vars(fresh))
        if current is not None and current is not task:
            current.__dict__.update(vars(fresh))

    async def persist_task(self, task: Task, *, original=None) -> None:
        """Merge edited fields with the stored task."""
        if task.id is None:
            data = task.to_dict()
            data["id"] = await db.save_task(data)
            self._sync_task(task, data)
            return
        before = task.saved_metadata if original is None else original
        edited = {k: v for k, v in task.editable_metadata().items() if v != before[k]}
        data = {"id": task.id, **edited}
        await db.save_task(data, expected={k: before[k] for k in edited})
        self._sync_task(task, data)

    async def save_edit(self, task: Task, candidate: Task, *, original=None) -> None:
        await self.persist_task(candidate, original=task.saved_metadata if original is None else original)
        task.__dict__.update(vars(candidate))

    async def append_note(self, task: Task, note: str) -> None:
        data = {"id": task.id}
        await db.save_task(data, append_note=note)
        self._sync_task(task, data)

    async def update_task_details(self, task: Task, *, title: str,
                                  estimated_seconds: int, due_date: Optional[date],
                                  project_id: Optional[str], notes: str,
                                  recurrent: bool, frequency: str, interval: int,
                                  weekdays: List[int], from_completion: bool,
                                  until: Optional[date], reminder_time: Optional[str] = None,
                                  reminder_weekdays: Optional[List[int]] = None,
                                  reading: Optional[bool] = None, original=None) -> None:
        """Validate and persist one metadata edit without altering tracked time."""
        if not title.strip() or len(title.strip()) > 500:
            raise ValueError("details_invalid_title")
        if type(estimated_seconds) is not int or not 0 <= estimated_seconds <= 604800:
            raise ValueError("details_invalid_estimate")
        if project_id is not None and not any(p.id == project_id for p in self.state.projects):
            raise ValueError("details_invalid_project")
        frequency_value = RecurrenceFrequency(frequency)
        if recurrent and (type(interval) is not int or not 1 <= interval <= 1000):
            raise ValueError("details_invalid_interval")
        if any(type(day) is not int or not 0 <= day <= 6 for day in weekdays):
            raise ValueError("details_invalid_interval")
        reminder_days = sorted(set(reminder_weekdays or []))
        if reminder_time:
            from datetime import time as clock_time
            try:
                parsed = clock_time.fromisoformat(reminder_time)
                if parsed.tzinfo or parsed.second or parsed.microsecond:
                    raise ValueError()
                reminder_time = parsed.strftime("%H:%M")
            except ValueError:
                raise ValueError("details_invalid_reminder")
            if any(type(day) is not int or not 0 <= day <= 6 for day in reminder_days):
                raise ValueError("details_invalid_reminder")
            if not due_date and not reminder_days:
                raise ValueError("details_reminder_needs_date")
        else:
            reminder_days = []
        reading_since = task.reading_since
        if reading is True and not reading_since:
            reading_since = datetime.now().isoformat()
        elif reading is False:
            reading_since = None
        candidate = replace(task, reading_since=reading_since, reminder_time=reminder_time or None,
                            reminder_weekdays=reminder_days, title=title.strip(), estimated_seconds=estimated_seconds,
                            due_date=due_date, project_id=project_id, notes=notes,
                            recurrent=recurrent, recurrence_frequency=frequency_value,
                            recurrence_interval=interval if recurrent else 1,
                            recurrence_weekdays=sorted(set(weekdays)) if recurrent and frequency == "weeks" else [],
                            recurrence_from_completion=from_completion if recurrent else False,
                            recurrence_end_type="on_date" if recurrent and until else "never",
                            recurrence_end_date=until if recurrent else None)
        if recurrent and candidate.due_date is None:
            set_initial_recurrence_date(candidate)
            if candidate.due_date is None:
                raise ValueError("details_invalid_until")
        if recurrent and until and until < candidate.due_date:
            raise ValueError("details_invalid_until")
        await self.save_edit(task, candidate, original=original)

    def apply_spent(self, affected: Dict[int, int]) -> None:
        """Apply recomputed spent_seconds from an entry mutation to in-memory tasks.

        Entry helpers return {task_id: new_spent}; callers MUST funnel that here so
        the in-memory Task matches the DB without a full reload.
        """
        for task_id, new_spent in affected.items():
            t = self.state.get_task_by_id(task_id)
            if t is not None:
                t.spent_seconds = new_spent
                event_bus.emit(AppEvent.TASK_UPDATED, t)

    async def rename_task(self, task: Task, new_title: str) -> None:
        await self.save_edit(task, replace(task, title=new_title))

    async def set_task_due_date(self, task: Task, due_date: Optional[date]) -> None:
        if due_date is None and task.recurrent and not task.recurrence_from_completion:
            raise ValueError("Clear recurrence before removing its due date")
        await self.save_edit(task, replace(task, due_date=due_date))

    async def set_task_estimate(self, task: Task, estimated_seconds: int) -> None:
        await self.save_edit(task, replace(task, estimated_seconds=estimated_seconds))

    async def set_task_completed_at(self, task: Task, completed_at: Optional[datetime]) -> None:
        """Set or clear a task's completion timestamp with rollback on failure.

        Clamps to now: a task cannot have been completed in the future.
        """
        if completed_at is not None:
            completed_at = min(completed_at, datetime.now())
        await self.save_edit(task, replace(task, completed_at=completed_at))

    @asynccontextmanager
    async def _finish_timer(self, task_id):
        timer = registry.get(Services.TIMER)
        scope = timer.reserve_finish(task_id) if timer else nullcontext()
        async with scope as stage:
            async with db.atomic() if stage else nullcontext():
                if stage:
                    await stage()
                yield

    async def complete_task(
        self, task: Task, completed_at: Optional[datetime] = None, *,
        failed: bool = False, duration_seconds: int = 0,
    ) -> Optional[Task]:
        """Complete once and return any successor."""
        if type(duration_seconds) is not int or duration_seconds < 0:
            raise ValueError("Expected non-negative whole seconds")
        now = datetime.now()
        if duration_seconds and completed_at and completed_at > now + timedelta(minutes=1):
            raise ValueError("time entry cannot be in the future")
        completed_at = now if completed_at is None else min(completed_at, now)
        async with self._finish_timer(task.id), db.atomic() if duration_seconds else nullcontext():
            if duration_seconds:
                current = await db.load_task_by_id(task.id)
                if current is None:
                    raise DatabaseError("Task no longer exists")
                if not current["is_done"]:
                    entries = registry.get(Services.TIME_ENTRY) or TimeEntryService()
                    await entries.add_manual_entry(
                        task.id, completed_at - timedelta(seconds=duration_seconds), completed_at
                    )
            completed, successor = await db.complete_task_and_continue(
                task.id, completed_at, failed, self._next_occurrence
            )
        if completed is not None:
            self._sync_task(task, completed)
        return Task.from_dict(successor) if successor is not None else None

    @staticmethod
    def _next_occurrence(row: Dict[str, Any], *, as_of=None) -> Optional[Dict[str, Any]]:
        if not row["recurrent"]:
            return None
        task = Task.from_dict(row)
        if task.recurrence_from_completion:
            next_date = calculate_next_recurrence_from_date(task, task.completed_at.date())
        else:
            next_date = calculate_next_recurrence(task, as_of)
        return task.create_next_occurrence(next_date).to_dict() if next_date else None

    async def uncomplete_task(self, task: Task) -> bool:
        """Mark a completed task as not done. UI should call refresh() after this."""
        data = {"id": task.id, "is_done": 0, "is_failed": 0, "completed_at": None}
        removed = None
        async with db.guard_generation(task.data_generation), db.atomic() as conn:
            row = await db.load_task_by_id(task.id)
            if row is None or not row["is_done"]:
                return False
            if row["series_id"]:
                later = await conn.execute_fetchall(
                    "SELECT id, is_done FROM tasks WHERE series_id=? AND (id>? OR (is_done=0 AND id<>?))",
                    (row["series_id"], task.id, task.id),
                )
                if later:
                    if len(later) != 1 or later[0]["is_done"] or later[0]["id"] < task.id:
                        return False
                    child = Task.from_dict(await db.load_task_by_id(later[0]["id"]))
                    if not row["completed_at"]:
                        return False
                    created = child.created_at or row["completed_at"]
                    candidate = self._next_occurrence(row, as_of=created.date())
                    timer = registry.get(Services.TIMER)
                    if (not candidate or child.saved_metadata != Task.from_dict(candidate).saved_metadata
                            or child.spent_seconds or child.postponements
                            or (timer and timer.running and timer.active_task.id == child.id)
                            or await db.load_time_entries_for_task(child.id)):
                        return False
                    await db.delete_task(child.id)
                    removed = child
            await db.save_task(data, expected={"is_done": 1})
        if removed:
            self._sm.remove_task_from_any(removed)
            event_bus.emit(AppEvent.TASK_DELETED, removed)
        self._sync_task(task, data)
        return True

    async def delete_for_undo(self, task: Task, *, series=False):
        async with db.guard_generation(task.data_generation):
            if series and task.series_id:
                timer = registry.get(Services.TIMER)
                if timer:
                    ids = await db.recurring_task_ids(task.series_id)
                    await timer.finish_matching(lambda active: active.id in ids)
                return await db.delete_with_undo(task.id, task.series_id)
            async with self._finish_timer(task.id):
                return await db.delete_with_undo(task.id)

    async def restore_deleted(self, snapshot):
        await db.restore_deleted(snapshot)
        await self.refresh_state_tasks()

    async def delete_task(self, task: Task) -> None:
        """Delete a task from the database. UI should call refresh() after this."""
        if task.id:
            async with db.guard_generation(task.data_generation), self._finish_timer(task.id):
                await db.delete_task(task.id)

    async def delete_all_recurring_tasks(self, task: Task) -> int:
        """Delete linked occurrences and return their count."""
        async with db.guard_generation(task.data_generation):
            return await self._delete_series(task)

    async def _delete_series(self, task: Task) -> int:
        row = await db.load_task_by_id(task.id)
        if row is None:
            return 0
        series_id = row["series_id"]
        if task.series_id and task.series_id != series_id:
            return 0
        if series_id is None:
            async with self._finish_timer(task.id):
                await db.delete_task(task.id)
            return 1
        timer = registry.get(Services.TIMER)
        if timer is not None:
            member_ids = await db.recurring_task_ids(series_id)
            await timer.finish_matching(lambda active: active.id in member_ids)
        return await db.delete_recurring_series(task.id, series_id)

    async def duplicate_task(self, task: Task) -> Task:
        """Duplicate a task. UI should call refresh() after this."""
        new_task = Task.from_dict(task.to_dict())
        new_task.id = None
        new_task.series_id = None
        new_task.title = f"{task.title} (copy)"
        # A duplicate starts fresh: never carry over the source's completion stamp,
        # or a pending copy would look already-completed in stats.
        new_task.completed_at = None
        new_task.spent_seconds = 0
        new_task.initial_estimated_seconds = None
        new_task.postponements = 0
        new_task.is_failed = False
        new_task.points_time_baseline_seconds = 0
        new_task.points_excluded = False
        data = new_task.to_dict()
        data["id"] = await db.save_task(data)
        return Task.from_dict(data)

    @staticmethod
    def postponed_date(due_date: Optional[date]) -> date:
        return max(due_date or date.min, date.today()) + timedelta(days=1)

    async def postpone_task(self, task: Task) -> Optional[date]:
        due_date = self.postponed_date(task.due_date)
        if task.id is None:
            if task.due_date is not None or not task.reading_since:
                await self.set_task_due_date(task, due_date)
        else:
            data = {"id": task.id, "due_date": due_date}
            await db.save_task(data, expected={"due_date": task.saved_metadata["due_date"]}, postpone=True)
            self._sync_task(task, data)
        return task.due_date

    async def ensure_history(self) -> None:
        if not self.state.history_loaded:
            await self.refresh_state_tasks()

    async def load_task(self, task_id: int, *, pending_only: bool = False) -> Optional[Task]:
        row = await db.load_task_by_id(task_id)
        current = self.state.get_task_by_id(task_id)
        if current is not None:
            self._sm.remove_task_from_any(current)
        if not row or row.get("is_draft"):
            return None
        task = Task.from_dict(row)
        if row["is_done"]:
            self._sm.add_done_task(task)
            return None if pending_only else task
        self._sm.add_task(task)
        return task

    @staticmethod
    async def _read_history() -> tuple[list[Task], list[Task]]:
        pending, done = [], []
        for row in await db.load_tasks():
            if not row.get("is_draft"):
                (done if row["is_done"] else pending).append(Task.from_dict(row))
        return pending, done

    async def refresh_state_tasks(self) -> None:
        """Reload tasks for shared state."""
        self._sm.replace_tasks(*await self._read_history())
        self.state.history_loaded = True

    async def get_calendar_tasks(self, start: date, end: date) -> dict[date, tuple[list[Task], list[Task]]]:
        days = {}
        for row in await db.load_tasks_filtered(calendar_range=(start, end)):
            task = Task.from_dict(row)
            day = task.completed_at.date() if row["is_done"] and task.completed_at else task.due_date
            pending, done = days.setdefault(day, ([], []))
            (done if row["is_done"] else pending).append(task)
        return days

    async def get_filtered_tasks(
        self,
        done_limit: int = 50,
        nav: Optional[NavItem] = None,
        project_ids: Optional[List[str]] = None,
    ) -> Tuple[List[Task], List[Task]]:
        """Get filtered tasks using efficient SQL queries.

        Args:
            done_limit: Maximum number of done tasks to return (prevents loading
                       thousands of historical tasks into memory).
            nav: Navigation filter. Falls back to self.state.selected_nav if None.
            project_ids: Project IDs to filter by. Falls back to self.state.selected_projects if None.

        Returns:
            Tuple of (pending_tasks, done_tasks) filtered by current navigation.
        """
        if nav is None:
            nav = self.state.selected_nav
        if nav == NavItem.UNASSIGNED:
            rows = await db.load_tasks_filtered(is_done=False, unassigned_only=True)
            tasks = [Task.from_dict(row) for row in rows]
            return sorted(tasks, key=lambda task: task.due_date or date.max), []
        effective_project_ids = project_ids if project_ids is not None else list(self.state.selected_projects)
        today = date.today()

        # Build filter parameters based on navigation
        pending_kwargs: dict = {"is_done": False}
        done_kwargs: dict = {"is_done": True, "limit": done_limit}

        # Apply nav-based date filter
        if nav == NavItem.TODAY:
            if self.state.task_filter == TaskFilter.NEXT:
                # Next: future tasks only
                pending_kwargs["due_date_gt"] = today
                done_kwargs["due_date_gt"] = today
            else:
                # Today: due today or overdue; Done = completed today (real
                # completion day, with a due_date fallback for legacy rows).
                pending_kwargs["due_date_lte"] = today
                done_kwargs.pop("due_date_eq", None)
                done_kwargs["completed_on"] = today
        elif nav == NavItem.INBOX:
            pending_kwargs["due_date_is_null"] = True
            done_kwargs["due_date_is_null"] = True

        # Apply project filter if any projects selected (combines with nav filter)
        if effective_project_ids:
            pending_kwargs["project_ids"] = effective_project_ids
            done_kwargs["project_ids"] = effective_project_ids

        # Query database with filters
        pending_dicts = await db.load_tasks_filtered(**pending_kwargs)
        done_dicts = await db.load_tasks_filtered(**done_kwargs)

        pending = [Task.from_dict(d) for d in pending_dicts]
        done = [Task.from_dict(d) for d in done_dicts]

        return pending, done

    async def reset(self) -> None:
        """Reset database to default state."""
        if self.before_reset is not None:
            try:
                await self.before_reset()
            except Exception as exc:
                raise DatabaseError("Cannot disconnect the local bridge") from exc
        await db.clear_all()
        await db.seed_default_data()
        await TaskService._seed_email_config()
        self.state.viewing_task_id = None
        self.state.selected_projects.clear()
        fresh = await TaskService.load_state_async(include_tasks=self.state.history_loaded)
        self._sm.replace_all(fresh.tasks, fresh.done_tasks, fresh.projects)
        self._copy_loaded_settings(fresh)

    def task_name_exists(self, name: str, exclude_task: Task) -> bool:
        """Check if a task name already exists (sync, in-memory check)."""
        all_active = [t.title.lower() for t in self.state.tasks if t != exclude_task]
        return name.lower() in all_active

    async def assign_project(self, task: Task, project_id: Optional[str]) -> None:
        await self.save_edit(task, replace(task, project_id=project_id))

    async def reorder_visible_tasks(self, ordered_visible_ids: List[int]) -> None:
        """Apply a reorder of the visible set without colliding with hidden tasks.

        The drag only knows the visible (filtered) rows. Renumbering just those
        0..N collides with tasks in other navs/projects that share that range. So:
        splice the new visible order into the GLOBAL order (hidden tasks keep their
        relative positions), then renumber every task 0..N-1 — globally unique and
        monotonic.
        """
        all_rows = await db.load_tasks()  # ordered by sort_order, id
        visible_set = set(ordered_visible_ids)
        remaining = list(ordered_visible_ids)
        new_order: List[int] = []
        for row in all_rows:
            tid = row.get("id")
            if tid in visible_set and remaining:
                new_order.append(remaining.pop(0))
            else:
                new_order.append(tid)
        task_orders = [(tid, i) for i, tid in enumerate(new_order) if tid is not None]
        if task_orders:
            await db.update_task_sort_orders(task_orders)
