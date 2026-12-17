import asyncio
import json
import sqlite3
from contextlib import asynccontextmanager, nullcontext
from datetime import date, datetime, timedelta
from pathlib import Path

import database
from config import MIN_TIMER_SECONDS
from database import db
from database.helpers import DATA_GENERATION_SETTING, _deserialize_task_row, claim_notification
from events import AppEvent, event_bus
from models.entities import TimeEntry
from registry import Services, registry
from services.logic import TaskService
from services.timer import TimerService


ACTIONS = ("task_done", "task_postpone_1d")


def _socket_path():
    return Path(database.DB_PATH).resolve().with_name(".notification-actions.sock")


@asynccontextmanager
async def schedule_lock():
    import fcntl

    with _socket_path().with_suffix(".lock").open("a") as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                await asyncio.sleep(.1)
        yield


async def _finish_abandoned_timer(conn, task_id):
    rows = await conn.execute_fetchall(
        "SELECT * FROM time_entries WHERE task_id=? AND end_time IS NULL", (task_id,))
    for row in rows:
        entry = TimeEntry.from_dict(dict(row))
        seconds = TimerService.banked_recovery_seconds(entry)
        if seconds < MIN_TIMER_SECONDS:
            await conn.execute("DELETE FROM time_entries WHERE id=?", (entry.id,))
        else:
            end = entry.start_time + timedelta(seconds=seconds)
            await conn.execute("UPDATE time_entries SET end_time=?,heartbeat_at=NULL WHERE id=?",
                               (end.isoformat(), entry.id))
    if rows:
        await db._recompute_spent_in_conn(conn, task_id)


async def apply_action(event, *, live=False):
    action = event.get("action_id")
    if action not in ACTIONS or event.get("response_type") != "selectedNotificationAction":
        return "noop"
    try:
        payload = json.loads(event.get("payload", ""))
    except (TypeError, ValueError):
        return "noop"
    return await apply_task_action(action, payload, live=live, foreground=live)


def _unlocked_foreground(foreground):
    crypto = registry.get(Services.CRYPTO) if foreground else None
    return crypto is not None and crypto.is_unlocked


async def apply_task_action(action, payload, *, live, foreground=False):
    if action not in ACTIONS or not isinstance(payload, dict):
        return "noop"
    task_id, generation, token = (payload.get(key) for key in ("task_id", "data_generation", "action_token"))
    if (type(task_id) is not int or type(generation) is not int or not isinstance(token, str)
            or len(token) != 32 or "due_date" not in payload):
        return "noop"
    timer = registry.get(Services.TIMER) if live else None
    async with db.generation_lock:
        if live and generation != db.data_generation:
            return "noop"
        if timer and action == "task_done":
            async with db._get_connection() as conn:
                if await conn.execute_fetchall("SELECT 1 FROM notification_actions WHERE token=?", (token,)):
                    return "applied"
                rows = await conn.execute_fetchall("SELECT is_done,is_draft,due_date FROM tasks WHERE id=?", (task_id,))
            if not rows:
                return "missing"
            if rows[0]["is_done"] or rows[0]["is_draft"] or rows[0]["due_date"] != payload["due_date"]:
                return "noop"
            if await db.get_setting("encryption_enabled", False) and not _unlocked_foreground(foreground):
                return "locked"
        timer_scope = timer.finishing_task(task_id) if timer and action == "task_done" else nullcontext()
        async with timer_scope, db._transaction() as conn:
            settings = dict(await conn.execute_fetchall(
                "SELECT key,value FROM settings WHERE key IN (?,?)", (DATA_GENERATION_SETTING, "encryption_enabled")))
            if generation != int(settings.get(DATA_GENERATION_SETTING, 0)):
                return "noop"
            if json.loads(settings.get("encryption_enabled", "false")) and not _unlocked_foreground(foreground):
                return "locked"
            if await conn.execute_fetchall("SELECT 1 FROM notification_actions WHERE token=?", (token,)):
                return "applied"
            rows = await conn.execute_fetchall("SELECT * FROM tasks WHERE id=?", (task_id,))
            if not rows:
                return "missing"
            if rows[0]["is_done"] or rows[0]["is_draft"] or rows[0]["due_date"] != payload["due_date"]:
                return "noop"
            if action == "task_postpone_1d" and rows[0]["reading_since"] and rows[0]["due_date"] is None:
                return "noop"
            if not await claim_notification(conn, token):
                return "applied"
            previous = rows[0]
            task = _deserialize_task_row(previous)
            if action == "task_done":
                if not live:
                    await _finish_abandoned_timer(conn, task_id)
                successor = await db._finish_occurrence(conn, task, previous, datetime.now(), False, TaskService._next_occurrence)
                result = "done"
            else:
                task["due_date"] = (task["due_date"] or date.today()) + timedelta(days=1)
                await db._save_task(conn, task, previous)
                result = "postponed"
        if live:
            from models.entities import Task

            service = registry.get(Services.TASK)
            current = service.state.get_task_by_id(task_id)
            if current is not None:
                service._sync_task(current, task)
            if service.state.history_loaded:
                await service.refresh_state_tasks()
            updated = Task.from_dict(task)
            if result == "done":
                event_bus.emit(AppEvent.TASK_COMPLETED, updated)
                if successor:
                    event_bus.emit(AppEvent.TASK_CREATED, Task.from_dict(successor))
            else:
                event_bus.emit(AppEvent.TASK_UPDATED, updated)
                event_bus.emit(AppEvent.TASK_POSTPONED, updated)
            event_bus.emit(AppEvent.REFRESH_UI)
        return result


async def listen(service):
    path = _socket_path()
    path.unlink(missing_ok=True)

    async def receive(reader, writer):
        try:
            event = json.loads(await asyncio.wait_for(reader.readline(), 10))
            if event.get("renew") is True:
                result = "renew"
            else:
                result = "locked" if service._is_app_locked() else await apply_action(event, live=True)
            if result in ("done", "postponed", "applied", "renew"):
                if await service._run_reschedule_now() is False:
                    result = "locked"
            writer.write(b"locked\n" if result == "locked" else b"ok\n")
            await writer.drain()
        finally:
            writer.close()

    return await asyncio.start_unix_server(receive, path=path)


async def renew(item):
    await _dispatch({"renew": True})


async def handle(item):
    await _dispatch(item.payload)


async def _dispatch(payload):
    from flet_android_background import RetryWork

    try:
        try:
            reader, writer = await asyncio.open_unix_connection(_socket_path())
        except (FileNotFoundError, ConnectionRefusedError):
            result = "renew" if payload.get("renew") is True else await apply_action(payload)
            if result == "locked":
                raise RetryWork()
            if result in ("done", "postponed", "applied", "renew"):
                await _rebuild_alarms(payload)
        else:
            try:
                writer.write(json.dumps(payload).encode() + b"\n")
                await writer.drain()
                if await asyncio.wait_for(reader.readline(), 30) != b"ok\n":
                    raise RetryWork()
            finally:
                writer.close()
                await writer.wait_closed()
    except (OSError, sqlite3.OperationalError, TimeoutError) as error:
        raise RetryWork() from error
    finally:
        await db.close()


async def _rebuild_alarms(event):
    from flet_android_notifications import background_scheduler
    from services.notification_service import NotificationBackend, NotificationService

    async with schedule_lock(), background_scheduler(event) as native:
        state = await TaskService.load_state_async(include_tasks=False)
        protected = await db.get_setting("encryption_enabled", False)
        service = NotificationService()
        service._backend = NotificationBackend.FLET_EXTENSION
        service._flet_notifications = native
        service._get_state = lambda: state
        service._lock_state_provider = lambda: protected
        service._headless_actions = not protected
        if await service._schedule_all_digests() is False:
            from flet_android_background import RetryWork
            raise RetryWork()
