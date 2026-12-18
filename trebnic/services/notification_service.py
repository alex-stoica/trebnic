"""Task digests, inactivity reminders and timer alerts; Android alarms or desktop polling."""
import asyncio
from bisect import insort
from hashlib import sha256
import json
import logging
import os
import threading
from uuid import uuid4
from flet import PagePlatform
from datetime import date, datetime, timedelta, time
from enum import Enum
from functools import partial
from contextlib import nullcontext
from typing import Any, Callable, Dict, Iterator, List, Optional

from config import (
    DIGEST_NOTIFICATION_ID,
    INACTIVITY_NOTIFICATION_ID,
    UNASSIGNED_REVIEW_NOTIFICATION_ID,
    READING_NOTIFICATION_ID,
    PREVIEW_NOTIFICATION_ID,
    OVERDUE_NOTIFICATION_ID,
    TASK_NUDGE_NOTIFICATION_ID,
    TASK_NUDGE_SUMMARY_NOTIFICATION_ID,
    NOTIFICATION_HORIZON_DAYS,
    NOTIFICATION_HORIZON_STRIDE,
    TASK_NUDGE_MAX_PER_DAY,
    PermissionResult,
)
from database import db, DatabaseError
from database.helpers import ALARM_GENERATION_SETTING
from events import event_bus, AppEvent, Subscription
from i18n import format_count, format_date, t
from models.entities import Task
from registry import registry, Services

logger = logging.getLogger(__name__)

ANDROID_13_API_LEVEL = 33
SCHEDULER_INTERVAL_SECONDS = 60
RESCHEDULE_DEBOUNCE_SECONDS = 2.0
RESCHEDULE_STALE_SECONDS = 15 * 60
_LEGACY_TASK_NUDGE_IDS = (10000, 10001, 10002, 10099)
_FIXED_ALARM_IDS = frozenset({
    UNASSIGNED_REVIEW_NOTIFICATION_ID, READING_NOTIFICATION_ID,
    *(base + day * NOTIFICATION_HORIZON_STRIDE
      for base in (DIGEST_NOTIFICATION_ID, PREVIEW_NOTIFICATION_ID, OVERDUE_NOTIFICATION_ID,
                   *_LEGACY_TASK_NUDGE_IDS, TASK_NUDGE_SUMMARY_NOTIFICATION_ID,
                   *range(TASK_NUDGE_NOTIFICATION_ID, TASK_NUDGE_NOTIFICATION_ID + TASK_NUDGE_MAX_PER_DAY))
      for day in range(NOTIFICATION_HORIZON_DAYS)),
})
_ALARM_BUDGET = 420
_ALARM_KEYS = ("custom_reminder_alarm_ids", "inactivity_alarm_ids")


class OverdueDigestResult(Enum):
    SENT = "overdue_digest_sent"
    EMPTY = "no_overdue_tasks"
    FAILED = "test_notification_failed"


class NotificationBackend(Enum):
    """Available notification backends."""
    FLET_EXTENSION = "flet_extension"
    PLYER = "plyer"
    NONE = "none"


PLYER_AVAILABLE = False
FLET_EXTENSION_AVAILABLE = False

try:
    from flet_android_notifications import FletAndroidNotifications, NotificationError, BigTextStyle, InboxStyle
    FLET_EXTENSION_AVAILABLE = True
    logger.info("Flet Android notifications extension available")
except ImportError:
    logger.info("flet_android_notifications not available")

try:
    from plyer import notification as plyer_notification
    PLYER_AVAILABLE = True
except ImportError:
    logger.info("plyer not available")


def _detect_notification_backend(platform: PagePlatform) -> NotificationBackend:
    if platform in {PagePlatform.ANDROID, PagePlatform.ANDROID_TV} and FLET_EXTENSION_AVAILABLE:
        return NotificationBackend.FLET_EXTENSION
    if platform in {PagePlatform.WINDOWS, PagePlatform.MACOS, PagePlatform.LINUX} and PLYER_AVAILABLE:
        return NotificationBackend.PLYER
    return NotificationBackend.NONE


class NotificationService:
    """Manages daily digest notifications and immediate timer-complete alerts."""

    _instance: Optional["NotificationService"] = None
    _instance_lock = threading.Lock()

    def __new__(cls) -> "NotificationService":
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self) -> None:
        if self._initialized:
            return

        self._backend = NotificationBackend.NONE

        self._page = None
        self._schedule_async: Optional[Callable[..., asyncio.Task]] = None
        self._get_state: Optional[Callable[[], Any]] = None
        self._lock_state_provider: Optional[Callable[[], bool]] = None

        self._flet_notifications = None
        self._running = False
        self._action_server = None
        self._headless_actions = False
        self.exact_access: Optional[bool] = None
        self._stop_event: asyncio.Event = asyncio.Event()
        self._subscriptions: List[Subscription] = []
        self._reschedule_task: Optional[Any] = None
        self._reschedule_worker_active = False
        self._reschedule_dirty = False
        self._reschedule_debounce_seconds = RESCHEDULE_DEBOUNCE_SECONDS
        self._last_reschedule_at: Optional[datetime] = None
        self._renewal_enabled = None
        self._alarm_plan = None
        self._deferred_alarms = 0
        self._scheduled_ids = None
        self._failed_ids = set()
        self._private_plan = False
        self._exact_denied = False
        self._urgent_overflow = 0
        self._alarm_receipts = {}
        self._pending_payloads = {}
        self._active_reminders = {}
        self._dated_window = None

        self._initialized = True

    def inject_dependencies(
        self,
        page: Any,
        async_scheduler: Callable[..., asyncio.Task],
        get_state: Callable[[], Any],
    ) -> None:
        self._page = page
        self._schedule_async = async_scheduler
        self._get_state = get_state

        self.exact_access = None
        self._backend = _detect_notification_backend(page.platform)
        self._flet_notifications = None
        if self._backend == NotificationBackend.FLET_EXTENSION:
            self._flet_notifications = FletAndroidNotifications(on_notification_tap=self._on_notification_tapped)
            logger.warning(f"[NOTIF] FletAndroidNotifications created: {self._flet_notifications is not None}")

    # ── Permission handling ───────────────────────────────────────────

    async def request_permission(self) -> PermissionResult:
        if self._backend == NotificationBackend.PLYER:
            return PermissionResult.GRANTED

        if self._backend == NotificationBackend.FLET_EXTENSION and self._flet_notifications is not None:
            try:
                result = await self._flet_notifications.request_permissions()
                logger.warning(f"[NOTIF] request_permissions raw result: {result!r}")
                granted = str(result).lower() == "true"
                return PermissionResult.GRANTED if granted else PermissionResult.DENIED
            except NotificationError as e:
                logger.error(f"[NOTIF] Error requesting notification permission: {e}")
                return PermissionResult.DENIED

        return PermissionResult.NOT_REQUIRED

    async def check_exact_access(self, *, reschedule: bool = False) -> Optional[bool]:
        if (self._backend != NotificationBackend.FLET_EXTENSION or self._page is None
                or self._flet_notifications is None):
            return None
        try:
            allowed = await self._flet_notifications.can_schedule_exact_notifications()
        except (NotificationError, OSError, RuntimeError) as error:
            logger.warning("Cannot check alarm access: %s", error)
            return None
        if type(allowed) is not bool:
            return None
        changed = self.exact_access != allowed
        self.exact_access = allowed
        if changed and reschedule and self._is_notifications_enabled():
            self.request_reschedule("alarm_access", urgent=True)
        return allowed

    async def request_exact_alarm_permission(self) -> PermissionResult:
        if self._backend != NotificationBackend.FLET_EXTENSION:
            return PermissionResult.GRANTED
        if self._flet_notifications is None:
            return PermissionResult.NOT_REQUIRED
        try:
            if await self.check_exact_access(reschedule=True):
                return PermissionResult.GRANTED
            await self._flet_notifications.request_exact_alarm_permission()
            allowed = await self.check_exact_access(reschedule=True)
            return PermissionResult.GRANTED if allowed else PermissionResult.DENIED
        except (NotificationError, OSError, RuntimeError) as e:
            logger.error(f"Error requesting exact alarm permission: {e}")
            return PermissionResult.DENIED

    # ── Scheduler lifecycle ───────────────────────────────────────────

    def start_scheduler(self) -> None:
        if self._running:
            return
        if self._schedule_async is None:
            raise RuntimeError("NotificationService dependencies not injected")

        self._running = True
        self._stop_event.clear()
        self._subscribe_to_events()

        # Desktop needs a polling loop; Android uses AlarmManager
        if self._backend == NotificationBackend.PLYER:
            self._schedule_async(self._scheduler_loop)

        # Schedule digest alarms on startup
        self.request_reschedule("startup", urgent=True)
        logger.info("Notification scheduler started")

    def stop_scheduler(self) -> None:
        self._running = False
        self._headless_actions = False
        if self._action_server is not None:
            self._action_server.close()
            self._action_server = None
        self._alarm_receipts.clear()
        self._stop_event.set()
        self._reschedule_dirty = False
        self._reschedule_worker_active = False
        if self._reschedule_task is not None:
            cancel = getattr(self._reschedule_task, "cancel", None)
            if callable(cancel):
                cancel()
        self._reschedule_task = None
        self._unsubscribe_from_events()
        logger.info("Notification scheduler stopped")

    def _subscribe_to_events(self) -> None:
        """Subscribe to every event that can change digest content, count, or language.

        The Android backend bakes body+style into the alarm at schedule time, so any
        mutation that affects what tomorrow's digest *would* say has to trigger a
        full reschedule.
        """
        for evt in (
            AppEvent.TASK_CREATED, AppEvent.TASK_UPDATED, AppEvent.TASK_COMPLETED,
            AppEvent.TASK_UNCOMPLETED, AppEvent.TASK_DELETED, AppEvent.TASK_POSTPONED,
            AppEvent.TASK_DUPLICATED, AppEvent.TASK_RENAMED,
            AppEvent.PROJECT_DELETED, AppEvent.PROJECT_UPDATED,
            AppEvent.DATA_RESET, AppEvent.LANGUAGE_CHANGED,
            AppEvent.TIMER_STARTED, AppEvent.TIMER_STOPPED,
        ):
            self._subscriptions.append(event_bus.subscribe(evt, self._on_task_mutation))

    def _unsubscribe_from_events(self) -> None:
        for sub in self._subscriptions:
            sub.unsubscribe()
        self._subscriptions.clear()

    def _on_task_mutation(self, data: Any) -> None:
        """Reschedule digests so Android alarm body reflects the latest task list."""
        self.request_reschedule("task_mutation")

    def request_reschedule(self, reason: str = "change", *, urgent: bool = False) -> None:
        """Queue one coalesced Android alarm rebuild.

        Android notification payloads are baked into AlarmManager entries, so task
        changes still need a rebuild. The expensive part is repeatedly cancelling
        and recreating the whole horizon while the user is editing; this method
        collapses bursts of changes into one worker.
        """
        if not self._running or self._schedule_async is None:
            return

        self._reschedule_dirty = True
        if self._reschedule_worker_active:
            logger.debug(f"[NOTIF] reschedule already queued; reason={reason}")
            return

        delay = 0.0 if urgent else self._reschedule_debounce_seconds
        self._reschedule_worker_active = True

        async def _run() -> None:
            await self._reschedule_worker(delay, reason)

        try:
            self._reschedule_task = self._schedule_async(_run)
        except RuntimeError as e:
            self._reschedule_task = None
            self._reschedule_worker_active = False
            logger.warning(f"[NOTIF] Could not queue reschedule ({reason}): {e}")

    def request_reschedule_if_stale(self, reason: str = "stale") -> bool:
        """Queue a rebuild only when resume/day rollover could leave alarms stale."""
        if not self._running:
            return False

        now = datetime.now()
        if (
            self._last_reschedule_at is None
            or self._last_reschedule_at.date() != now.date()
            or now - self._last_reschedule_at >= timedelta(seconds=RESCHEDULE_STALE_SECONDS)
        ):
            self.request_reschedule(reason, urgent=True)
            return True
        return False

    async def _prepare_task_actions(self):
        if self._backend != NotificationBackend.FLET_EXTENSION or self._flet_notifications is None:
            return
        from services import notification_actions
        from services.auth import SETTING_ENCRYPTION_ENABLED
        if await db.get_setting(SETTING_ENCRYPTION_ENABLED, False):
            self._headless_actions = False
            return
        if self._action_server is None:
            try:
                server = await notification_actions.listen(self)
                try:
                    await self._flet_notifications.enable_background_scheduling(notification_actions.ACTIONS)
                    await self._flet_notifications.set_background_handler(
                        notification_actions.handle, action_ids=notification_actions.ACTIONS)
                except BaseException:
                    server.close()
                    await server.wait_closed()
                    raise
                self._action_server = server
            except (AttributeError, ImportError, NotificationError, OSError, RuntimeError) as error:
                logger.warning("Background notification actions unavailable: %s", error)
                return
        self._headless_actions = True

    async def _sync_renewal(self):
        if self._backend != NotificationBackend.FLET_EXTENSION or os.getenv("FLET_PLATFORM") != "android":
            return
        from flet_android_background import ForegroundService
        from services.notification_actions import renew

        enabled = self._is_notifications_enabled()
        if self._renewal_enabled == enabled:
            return
        worker = ForegroundService()
        name = "trebnic-reminders"
        if enabled:
            await worker.schedule_calendar(name, renew, hour=1, minute=15, timezone="UTC")
        else:
            await worker.cancel_calendar(name)
        self._renewal_enabled = enabled

    async def _run_reschedule_now(self) -> bool:
        async with db.generation_lock:
            self._last_reschedule_at = None
            self._reschedule_dirty = False
            await self._prepare_task_actions()
            from services.notification_actions import schedule_lock
            android = os.getenv("FLET_PLATFORM") == "android"
            async with schedule_lock() if android or self._action_server else nullcontext():
                ok = await self._schedule_all_digests() is not False
            try:
                await self._sync_renewal()
            except (ImportError, OSError, RuntimeError, ValueError) as error:
                logger.warning("Cannot update daily reminder job: %s", error)
                ok = False
            if ok:
                self._last_reschedule_at = datetime.now()
            return ok

    async def _reschedule_worker(self, initial_delay: float, reason: str) -> None:
        try:
            if initial_delay > 0:
                await asyncio.sleep(initial_delay)

            failures = 0
            while self._running and (self._reschedule_dirty or failures):
                if self._reschedule_dirty:
                    self._reschedule_dirty = False
                    failures = 0
                try:
                    ok = await self._run_reschedule_now()
                except (DatabaseError, OSError, RuntimeError) as error:
                    logger.error("Alarm rebuild failed (%s): %s", reason, error)
                    ok = False
                if not self._running:
                    break
                if self._reschedule_dirty:
                    await asyncio.sleep(self._reschedule_debounce_seconds)
                elif not ok and failures < 3:
                    await asyncio.sleep(5 * 2**failures)
                    failures += 1
                else:
                    break
        except asyncio.CancelledError:
            logger.info("[NOTIF] Notification reschedule worker cancelled")
        except (DatabaseError, OSError, RuntimeError) as e:
            logger.error(f"[NOTIF] Notification reschedule failed: {e}")
        finally:
            self._reschedule_worker_active = False
            self._reschedule_task = None

    # ── Desktop polling loop ──────────────────────────────────────────

    async def _scheduler_loop(self) -> None:
        """Desktop: poll every 60s, fire digests when their scheduled time passes."""
        logger.info("Notification scheduler loop started")
        try:
            while self._running and not self._stop_event.is_set():
                await asyncio.sleep(SCHEDULER_INTERVAL_SECONDS)
                if self._stop_event.is_set() or not self._running:
                    break
                try:
                    await self._check_and_fire_digests()
                except (DatabaseError, OSError, RuntimeError) as error:
                    logger.warning("Desktop reminder check failed: %s", error)
        except asyncio.CancelledError:
            logger.info("Notification scheduler loop cancelled")
        except (DatabaseError, OSError, RuntimeError) as e:
            logger.error(f"Error in notification scheduler loop: {e}")
            self._running = False

    async def _check_and_fire_digests(self) -> None:
        """Desktop: check if any digest notification should fire now."""
        if not self._is_notifications_enabled():
            return

        state = self._get_state() if self._get_state else None
        if state is None:
            return

        now = datetime.now()
        if self._allowed_time(now, state) != now:
            return
        today_str = now.date().isoformat()

        def delivery_time(target: time) -> time:
            return self._allowed_time(datetime.combine(now.date(), target), state).time()

        # Morning digest
        if state.daily_digest_enabled:
            await self._fire_digest_if_due(
                "daily_digest", delivery_time(state.daily_digest_time), today_str, now,
                self._build_morning_digest,
            )

        # Evening preview
        if state.evening_preview_enabled:
            await self._fire_digest_if_due(
                "evening_preview", delivery_time(state.evening_preview_time), today_str, now,
                partial(self._build_evening_preview, state=state),
            )

        # Overdue nudge
        if state.overdue_nudge_enabled:
            await self._fire_digest_if_due(
                "overdue_nudge", delivery_time(state.overdue_nudge_time), today_str, now,
                self._build_overdue_nudge,
            )

        # Actionable per-task nudges
        if state.task_nudges_enabled:
            await self._fire_task_nudges_if_due(delivery_time(state.task_nudge_time), today_str, now)
        await self._fire_custom_reminders(now, state)
        await self._fire_inactivity_reminder(state, now)
        await self._fire_unassigned_review(state, now)
        await self._reading_reminder(state, now, schedule=False)

    @staticmethod
    def _allowed_time(trigger: datetime, state: Any) -> datetime:
        if state is None or not state.quiet_hours_enabled:
            return trigger
        start, end = state.quiet_hours_start, state.quiet_hours_end
        if start is None or end is None:
            return trigger
        current = trigger.time()
        quiet = (current >= start or current < end) if start > end else start <= current < end
        if quiet:
            day = trigger.date() + timedelta(days=int(start > end and current >= start))
            return datetime.combine(day, end, tzinfo=trigger.tzinfo)
        return trigger

    def _reminder_slots(
        self, today: date, days: int, state: Any, trigger_for: Callable[[date], Optional[datetime]],
    ) -> Iterator[tuple[date, datetime]]:
        # Yesterday's reminder can still be waiting for this morning.
        for offset in range(-1, days):
            target = today + timedelta(days=offset)
            trigger = trigger_for(target)
            if trigger is not None:
                delivery = self._allowed_time(trigger, state)
                if delivery.date() >= today:
                    yield target, delivery

    @staticmethod
    def _review_after(now: datetime, days: int) -> datetime:
        earliest = now + timedelta(days=days)
        trigger = datetime.combine(earliest.date(), time(18))
        if trigger < earliest:
            trigger += timedelta(days=1)
        return trigger

    async def _review_slot(self, now: datetime, state: Any, *, skip_missed: bool) -> datetime:
        raw = await db.get_setting("unassigned_review_at", "")
        try:
            trigger = datetime.fromisoformat(raw)
            if trigger.tzinfo is not None:
                trigger = trigger.astimezone().replace(tzinfo=None)
        except (TypeError, ValueError):
            trigger = self._review_after(now, 7)
        delivery = self._allowed_time(trigger, state)
        if delivery <= now and (skip_missed or now - delivery > timedelta(hours=1)):
            trigger += ((now - delivery) // timedelta(days=14) + 1) * timedelta(days=14)
            delivery = self._allowed_time(trigger, state)
        if trigger.isoformat() != raw:
            await db.set_setting("unassigned_review_at", trigger.isoformat())
        return delivery

    async def _unassigned_review_content(self) -> Optional[Dict[str, Any]]:
        rows = await db.load_tasks_filtered(is_done=False, unassigned_only=True)
        if not rows:
            return None
        locked = self._is_app_locked()
        body = t("unlock_to_see_details") if locked else (
            t("unassigned_review_body").format(count=format_count(len(rows), "task_unit", "tasks")) + "\n"
            + "\n".join(row["title"][:100] for row in rows[:3])
        )
        return {
            "title": "Trebnic" if locked else t("unassigned_review_title"),
            "body": body,
            "payload": {"kind": "unassigned_review"},
            "actions": [{"id": "open_unassigned", "title": t("notif_action_open"),
                         "shows_user_interface": True, "cancel_notification": True}],
            "channel_id": "trebnic_organization", "channel_name": t("notification_organization_channel"),
            "channel_description": t("notification_organization_desc"),
            "group_key": "trebnic_organization", "visibility": "private", "category": "reminder",
        }

    async def _schedule_unassigned_review(self, state: Any) -> None:
        if not state.notifications_enabled:
            return
        content = await self._unassigned_review_content()
        if content is None:
            return
        trigger = await self._review_slot(datetime.now(), state, skip_missed=True)
        await self._plan_alarm(
            notification_id=UNASSIGNED_REVIEW_NOTIFICATION_ID, scheduled_time=trigger,
            task_id=None, **content,
        )

    async def _fire_unassigned_review(self, state: Any, now: datetime) -> None:
        if not state.notifications_enabled or self._allowed_time(now, state) != now:
            return
        content = await self._unassigned_review_content()
        if content is None:
            return
        trigger = await self._review_slot(now, state, skip_missed=False)
        if now < trigger:
            return
        if await self._deliver_immediate(notification_id=UNASSIGNED_REVIEW_NOTIFICATION_ID, **content):
            await db.set_setting("unassigned_review_at", self._review_after(now, 14).isoformat())

    async def _reading_reminder(self, state, now: datetime, *, schedule: bool) -> None:
        if not state.notifications_enabled or not state.reading_suggestions_enabled:
            return
        book = await db.get_reading_suggestion()
        if book is None:
            return
        task_id, title, last_activity = book
        trigger = self._review_after(last_activity, 7)
        saved = await db.get_setting("reading_suggestion_at")
        if saved:
            trigger = max(trigger, datetime.fromisoformat(saved))
        delivery = self._allowed_time(trigger, state)
        if schedule and delivery <= now:
            trigger += ((now - delivery) // timedelta(days=7) + 1) * timedelta(days=7)
            delivery = self._allowed_time(trigger, state)
        if not schedule and (now < delivery or self._allowed_time(now, state) != now):
            return
        locked = self._is_app_locked()
        content = dict(
            task_id=task_id, notification_id=READING_NOTIFICATION_ID,
            title="Trebnic" if locked else t("reading_mode"),
            body=t("unlock_to_see_details") if locked else t("reading_invitation").format(book=title),
            actions=[{"id": key, "title": t(key), "shows_user_interface": True, "cancel_notification": True}
                     for key in ("reading_start", "reading_later", "reading_stop")],
            payload={"kind": "reading"}, channel_id="trebnic_reading", channel_name=t("notification_reading_channel"),
            channel_description=t("reading_suggestions"), group_key="trebnic_reading", visibility="private",
        )
        if schedule:
            await self._plan_alarm(scheduled_time=delivery, reading_trigger=trigger, **content)
        elif await self._deliver_immediate(**content):
            await db.set_setting("reading_suggestion_at", self._review_after(now, 7).isoformat())

    async def change_reading_suggestions(self, state, action_id: str, token: str | None = None) -> None:
        from database.helpers import claim_notification

        if action_id == "reading_later":
            key, value = "reading_suggestion_at", self._review_after(datetime.now(), 14).isoformat()
        elif action_id == "reading_stop":
            key, value = "reading_suggestions_enabled", False
        else:
            return
        async with db._transaction() as conn:
            if token and not await claim_notification(conn, token):
                return
            await conn.execute("INSERT OR REPLACE INTO settings (key,value) VALUES (?,?)", (key, json.dumps(value)))
        if action_id == "reading_stop":
            state.reading_suggestions_enabled = False
        self.request_reschedule("reading_suggestions", urgent=True)

    @staticmethod
    def _inactivity_trigger(state: Any, target: date) -> Optional[datetime]:
        if not state.daily_digest_enabled:
            return None
        trigger = datetime.combine(target, state.daily_digest_time) + timedelta(hours=10)
        return trigger if trigger.date() == target else None

    async def _dated_rows(self, day: date, *, through: bool = False) -> list[dict]:
        if self._scheduled_ids is None:
            if through:
                return await db.load_tasks_filtered(is_done=False, due_date_lte=day)
            return await db.load_tasks_filtered(is_done=False, due_date_eq=day)
        if self._dated_window is None or day > self._dated_window[0]:
            end = day + timedelta(days=NOTIFICATION_HORIZON_DAYS + 1)
            rows = await db.load_tasks_filtered(is_done=False, due_date_lte=end)
            self._dated_window = end, rows
        rows = self._dated_window[1]
        if through:
            return [row for row in rows if row["due_date"] <= day]
        return [row for row in rows if row["due_date"] == day]

    async def _inactivity_tasks(self, target: date) -> List[Task]:
        if await db.has_task_activity_on(target):
            return []
        timer = registry.get(Services.TIMER)
        if target == date.today() and timer and timer.running and timer.active_task and timer.active_task.due_date == target:
            return []
        rows = await self._dated_rows(target)
        return [Task.from_dict(row) for row in rows]

    def _inactivity_actions(self) -> List[Dict[str, Any]]:
        return [
            {"id": action, "title": t(label), "shows_user_interface": action != "task_postpone_1d" or not self._headless_actions, "cancel_notification": True}
            for action, label in (
                ("task_complete_with_time", "notif_action_done"),
                ("task_postpone_1d", "notif_action_postpone"),
                ("task_cancel", "cancel"),
            )
        ]

    def _inactivity_content(self, task: Task, target: date, delivery: date) -> Dict[str, Any]:
        locked = self._is_app_locked()
        body = t("inactivity_reminder") if delivery == target else self._task_nudge_text(task, delivery)[1]
        return {
            "title": t("task_reminder") if locked else task.title,
            "body": t("unlock_to_see_details") if locked else body,
            "task_id": task.id,
            "actions": None if locked else self._inactivity_actions(),
            "payload": {"kind": "inactivity", "target_date": target.isoformat(),
                        "due_date": task.due_date.isoformat() if task.due_date else None},
            "group_key": "trebnic_inactivity", "visibility": "private", "category": "reminder",
        }

    async def _fire_inactivity_reminder(self, state: Any, now: datetime) -> None:
        if self._allowed_time(now, state) != now:
            return
        key = "last_inactivity_reminder_date"
        for target, delivery in self._reminder_slots(
            now.date(), 1, state, lambda day: self._inactivity_trigger(state, day)
        ):
            if delivery > now or await db.get_setting(key, "") == target.isoformat():
                continue
            complete = True
            for task in await self._inactivity_tasks(target):
                if not await self._deliver_once(
                    f"inactivity:{task.id}", target,
                    **self._inactivity_content(task, target, delivery.date()),
                    notification_id=INACTIVITY_NOTIFICATION_ID + task.id,
                ):
                    complete = False
            if complete:
                await db.set_setting(key, target.isoformat())

    async def _record_ids(self, key, ids):
        previous = await db.get_setting(key, [])
        await db.set_setting(key, list(dict.fromkeys([*ids, *previous])))

    async def _schedule_inactivity_reminders(self, state: Any) -> None:
        now = datetime.now()
        planned = []
        for target, delivery in self._reminder_slots(
            now.date(), NOTIFICATION_HORIZON_DAYS, state, lambda day: self._inactivity_trigger(state, day)
        ):
            if delivery <= now:
                continue
            for task in await self._inactivity_tasks(target):
                planned.append((task, target, delivery))
        ids = [INACTIVITY_NOTIFICATION_ID + i for i in range(len(planned))]
        await self._record_ids("inactivity_alarm_ids", ids)
        for nid, (task, target, delivery) in zip(ids, planned):
            await self._plan_alarm(
                notification_id=nid, scheduled_time=delivery,
                **self._inactivity_content(task, target, delivery.date()),
            )

    @staticmethod
    def _custom_reminder_trigger(task: Task, target: date) -> Optional[datetime]:
        """Explicit reminders leave the deadline and tracked time unchanged."""
        if task.completed_at or not task.reminder_time or (task.due_date and target > task.due_date):
            return None
        if task.reminder_weekdays:
            # Completing this week's goal early must not start next week's
            # reminders immediately. Anchor the window to its own deadline.
            if task.due_date and task.recurrent and task.recurrence_frequency.value == "weeks":
                window_start = task.due_date - timedelta(days=7 * task.recurrence_interval - 1)
                if target < window_start:
                    return None
            if target.weekday() not in task.reminder_weekdays:
                return None
        elif target != task.due_date:
            return None
        try:
            return datetime.combine(target, time.fromisoformat(task.reminder_time))
        except ValueError:
            return None

    async def _custom_reminder_tasks(self) -> List[Task]:
        rows = await db.load_tasks_filtered(is_done=False, with_reminder=True)
        return [Task.from_dict(row) for row in rows]

    async def _fire_custom_reminders(self, now: datetime, state=None) -> None:
        if self._allowed_time(now, state) != now:
            return
        ready = []
        for task in await self._custom_reminder_tasks():
            for _, delivery in self._reminder_slots(
                now.date(), 1, state, lambda day: self._custom_reminder_trigger(task, day)
            ):
                if delivery <= now and await db.get_setting(f"last_custom_reminder_{task.id}", "") != now.date().isoformat():
                    ready.append((task, delivery))
        for group in self._group_custom_reminders(ready):
            task = group[0][0]
            title, body = self._custom_reminder_text(group, now.date())
            if not await self._deliver_immediate(
                title, body, task_id=task.id,
                actions=None if not task.due_date or self._is_app_locked() else self._task_nudge_actions(),
                payload=self._task_nudge_payload(task, now.date()),
            ):
                continue
            for member, _ in group:
                await db.set_setting(f"last_custom_reminder_{member.id}", now.date().isoformat())

    @staticmethod
    def _group_custom_reminders(items):
        groups = {}
        for task, trigger in items:
            key = (trigger, task.id if task.due_date else None)
            groups.setdefault(key, []).append((task, trigger))
        return list(groups.values())

    def _custom_reminder_text(self, group, target):
        if group[0][0].due_date:
            return self._task_nudge_text(group[0][0], target)
        body = t("unlock_to_see_details") if self._is_app_locked() else "\n".join(task.title for task, _ in group)
        return t("undated_reminder_title"), body

    async def _schedule_custom_reminders(self, state=None) -> None:
        now = datetime.now()
        planned = []
        for task in await self._custom_reminder_tasks():
            horizon = NOTIFICATION_HORIZON_DAYS if task.due_date else 35
            for _, delivery in self._reminder_slots(
                now.date(), horizon + 1, state, lambda day: self._custom_reminder_trigger(task, day)
            ):
                if delivery > now:
                    planned.append((task, delivery))
        grouped = self._group_custom_reminders(planned)
        planned = []
        used = set()
        for group in grouped:
            task, delivery = group[0]
            group_key = f"task:{task.id}" if task.due_date else "undated"
            identity = f"{group_key}:{delivery.isoformat()}"
            nid = -1 - (int.from_bytes(sha256(identity.encode()).digest()[:4], "big") % 2**31)
            while nid in used:
                nid = -1 if nid == -(2**31) else nid - 1
            used.add(nid)
            planned.append((nid, group))
        # Save IDs before scheduling so an interrupted rebuild can be cancelled.
        await self._record_ids("custom_reminder_alarm_ids", [item[0] for item in planned])
        allowed = await self.check_exact_access() if planned else None
        mode = "inexact_allow_while_idle" if allowed is False else "exact_allow_while_idle"
        for nid, group in planned:
            task, trigger = group[0]
            target = trigger.date()
            title, body = self._custom_reminder_text(group, target)
            await self._plan_alarm(nid, title, body, trigger, task.id,
                actions=None if not task.due_date or self._is_app_locked() else self._task_nudge_actions(),
                payload=self._task_nudge_payload(task, target),
                visibility="private", category="reminder", schedule_mode=mode)

    async def _fire_digest_if_due(
        self,
        digest_key: str,
        scheduled_time: time,
        today_str: str,
        now: datetime,
        builder: Callable,
    ) -> None:
        """Fire a digest if it's past scheduled time and hasn't fired today."""
        if now.time() < scheduled_time:
            return

        setting_key = f"last_{digest_key}_date"
        last_fired = await db.get_setting(setting_key, "")
        if last_fired == today_str:
            return

        result = await builder(target_date=now.date(), raise_on_error=True)
        if result is None:
            # No tasks to report — mark as fired so we don't check again today
            await db.set_setting(setting_key, today_str)
            return

        title, body, style = result
        digest_actions = [{"id": "open_tasks", "title": t("notif_action_open")}]
        if await self._deliver_immediate(title, body, actions=digest_actions, style=style):
            await db.set_setting(setting_key, today_str)

    async def _fire_task_nudges_if_due(self, scheduled_time: time, today_str: str, now: datetime) -> None:
        """Desktop: fire actionable task nudges once per day when due."""
        if now.time() < scheduled_time:
            return

        setting_key = "last_task_nudges_date"
        last_fired = await db.get_setting(setting_key, "")
        if last_fired == today_str:
            return

        target = now.date()
        candidates = await self._load_task_nudge_candidates(target, raise_on_error=True)
        if not candidates or await self._deliver_task_nudges_now(candidates, target):
            await db.set_setting(setting_key, today_str)

    # ── Digest builders ───────────────────────────────────────────────
    # Each builder accepts an optional ``target_date`` so the caller can prebuild
    # a future day's digest (used by the Android rolling-horizon scheduler). The
    # query goes straight to the DB rather than ``state.tasks`` because the UI
    # mutation paths persist to SQLite without refreshing AppState in lockstep.

    async def _build_morning_digest(self, target_date: Optional[date] = None, *, raise_on_error=False) -> Optional[tuple]:
        """Build morning digest: tasks due on target_date. Returns (title, body, style)."""
        target = target_date if target_date is not None else date.today()
        try:
            rows = await self._dated_rows(target)
        except DatabaseError:
            if raise_on_error:
                raise
            return None
        if not rows:
            return "Trebnic", t("no_tasks_today_reminder"), None

        due_tasks = [Task.from_dict(r) for r in rows]
        title = "Trebnic"
        body = t("tasks_due_today").replace("{count}", str(len(due_tasks)))
        style = self._build_inbox_style(due_tasks)
        return title, body, style

    async def _build_evening_preview(self, target_date: Optional[date] = None, *, state=None, raise_on_error=False) -> Optional[tuple]:
        """Preview the upcoming day's tasks."""
        target = target_date if target_date is not None else date.today()
        due_day = target + timedelta(days=1)
        if state is not None:
            evening = datetime.combine(target, state.evening_preview_time)
            if self._allowed_time(evening, state).date() > target:
                due_day = target
        try:
            rows = await self._dated_rows(due_day)
        except DatabaseError:
            if raise_on_error:
                raise
            return None
        if not rows:
            return None

        due_tasks = [Task.from_dict(r) for r in rows]
        title = "Trebnic"
        body = t("tasks_due_today" if due_day == target else "tasks_due_tomorrow").format(count=len(due_tasks))
        style = self._build_inbox_style(due_tasks)
        return title, body, style

    async def _build_overdue_nudge(self, target_date: Optional[date] = None, *, raise_on_error: bool = False) -> Optional[tuple]:
        """Build overdue nudge: tasks with due_date strictly before target_date."""
        target = target_date if target_date is not None else date.today()
        # ``due_date_lte`` is inclusive; subtract one day to get strict-less-than.
        cutoff = target - timedelta(days=1)
        try:
            rows = await self._dated_rows(cutoff, through=True)
        except DatabaseError:
            if raise_on_error:
                raise
            return None
        if not rows:
            return None

        overdue_tasks = [Task.from_dict(r) for r in rows]
        title = "Trebnic"
        body = t("tasks_overdue").replace("{count}", str(len(overdue_tasks)))
        style = self._build_inbox_style(overdue_tasks)
        return title, body, style

    def _build_inbox_style(self, tasks: List[Task]) -> Any:
        """Build InboxStyle from task list. Returns BigTextStyle fallback if locked or extension unavailable."""
        if not FLET_EXTENSION_AVAILABLE:
            return None

        if self._is_app_locked():
            lines = [t("tasks_list_locked")]
            return InboxStyle(lines=lines)

        max_lines = 5
        lines = [task.title for task in tasks[:max_lines]]
        summary_text = None
        if len(tasks) > max_lines:
            summary_text = t("and_n_more").replace("{count}", str(len(tasks) - max_lines))
        return InboxStyle(lines=lines, summary_text=summary_text)

    async def _load_task_nudge_candidates(self, target_date: date, limit: Optional[int] = None, *, raise_on_error=False) -> List[Task]:
        """Load pending dated tasks that should receive actionable nudges."""
        try:
            rows = await self._dated_rows(target_date, through=True)
        except DatabaseError:
            if raise_on_error:
                raise
            return []

        tasks = [Task.from_dict(r) for r in rows if r.get("due_date") is not None and not r.get("reminder_time")]
        tasks.sort(key=lambda task: (task.due_date or date.max, task.sort_order, task.id or 0))
        return tasks[:limit] if limit is not None else tasks

    def _task_nudge_payload(self, task: Task, target_date: date) -> Dict[str, Any]:
        return {
            "kind": "task_nudge",
            "task_id": task.id,
            "due_date": task.due_date.isoformat() if task.due_date else None,
            "target_date": target_date.isoformat(),
        }

    def _task_nudge_actions(self) -> List[Dict[str, Any]]:
        return [
            {
                "id": "task_done",
                "title": t("notif_action_done"),
                "shows_user_interface": not self._headless_actions,
                "cancel_notification": True,
            },
            {
                "id": "task_postpone_1d",
                "title": t("notif_action_postpone"),
                "shows_user_interface": not self._headless_actions,
                "cancel_notification": True,
            },
            {
                "id": "task_start",
                "title": t("notif_action_start"),
                "shows_user_interface": True,
                "cancel_notification": True,
            },
        ]

    def _task_count_title(self, count: int) -> str:
        if count <= 1:
            return t("task_reminder")
        return t("task_nudge_count_many").replace("{count}", str(count))

    def _task_nudge_text(self, task: Task, target_date: date) -> tuple[str, str]:
        if self._is_app_locked():
            return self._task_count_title(1), t("unlock_to_see_details")

        title = task.title
        if task.due_date and task.due_date < target_date:
            body = t("task_nudge_overdue_body").replace("{date}", format_date(task.due_date, "%b %d"))
        elif task.due_date and task.due_date > target_date:
            body = t("task_reminder_before_due").format(date=format_date(task.due_date, "%d.%m"))
        else:
            body = t("task_nudge_due_today_body")
        return title, body

    def _task_nudge_summary(self, candidates: List[Task]) -> tuple[str, str, Any]:
        count = len(candidates)
        if self._is_app_locked():
            return self._task_count_title(count), t("unlock_to_see_details"), None

        title = t("task_nudges_summary_title").replace("{count}", str(count))
        body = t("task_nudges_summary_body")
        style = self._build_inbox_style(candidates)
        return title, body, style

    async def _deliver_once(self, slot, target, *args, **kwargs):
        key = "desktop_deliveries_" + str(target.toordinal() % 2)
        day = target.isoformat()
        ledger = await db.get_setting(key, {})
        sent = ledger.get(day, [])
        if slot in sent:
            return True
        if not await self._deliver_immediate(*args, **kwargs):
            return False
        await db.set_setting(key, {day: [*sent, slot]})
        return True

    async def _deliver_task_nudges_now(self, candidates: List[Task], target_date: date) -> bool:
        """Return whether every nudge succeeded."""
        if self._is_app_locked():
            title, body, style = self._task_nudge_summary(candidates)
            return await self._deliver_once("nudge:locked", target_date,
                title,
                body,
                payload={"kind": "task_nudge_summary", "target_date": target_date.isoformat()},
                actions=None,
                style=style,
                notification_id=TASK_NUDGE_SUMMARY_NOTIFICATION_ID,
                channel_id="trebnic_task_nudges",
                channel_name=t("task_nudges"), channel_description=t("task_nudges_desc"),
                group_key="trebnic_task_nudges",
                visibility="private",
                category="reminder",
            )

        complete = True
        shown = candidates[:TASK_NUDGE_MAX_PER_DAY]
        for slot, task in enumerate(shown):
            title, body = self._task_nudge_text(task, target_date)
            if not await self._deliver_once(f"nudge:{task.id}", target_date,
                title,
                body,
                task_id=task.id,
                payload=self._task_nudge_payload(task, target_date),
                actions=self._task_nudge_actions(),
                notification_id=TASK_NUDGE_NOTIFICATION_ID + slot,
                channel_id="trebnic_task_nudges",
                channel_name=t("task_nudges"), channel_description=t("task_nudges_desc"),
                group_key="trebnic_task_nudges",
                visibility="private",
                category="reminder",
            ):
                complete = False

        if len(candidates) > TASK_NUDGE_MAX_PER_DAY:
            title, body, style = self._task_nudge_summary(candidates)
            if not await self._deliver_once("nudge:summary", target_date,
                title,
                body,
                payload={"kind": "task_nudge_summary", "target_date": target_date.isoformat()},
                actions=[{"id": "open_tasks", "title": t("notif_action_open")}],
                style=style,
                notification_id=TASK_NUDGE_SUMMARY_NOTIFICATION_ID,
                channel_id="trebnic_task_nudges",
                channel_name=t("task_nudges"), channel_description=t("task_nudges_desc"),
                group_key="trebnic_task_nudges",
                set_as_group_summary=True,
                group_alert_behavior="summary",
                visibility="private",
                category="reminder",
            ):
                complete = False
        return complete

    # ── Digest scheduling (Android + reschedule after settings change) ──

    async def _schedule_all_digests(self) -> bool:
        if self._backend != NotificationBackend.FLET_EXTENSION:
            return True
        if self._get_state and self._get_state() is None:
            return False
        if (self._flet_notifications is not None and db.data_generation
                and await db.get_setting(ALARM_GENERATION_SETTING) != db.data_generation):
            try:
                self._alarm_receipts.clear()
                await self._flet_notifications.cancel_all()
            except (NotificationError, OSError) as error:
                logger.warning("Dataset cleanup failed: %s", error)
                return False
            await db.set_setting(ALARM_GENERATION_SETTING, db.data_generation)
        self._scheduled_ids = set()
        self._failed_ids.clear()
        self._urgent_overflow = 0
        self._exact_denied = False
        try:
            self._private_plan = bool(await db.get_setting("encryption_enabled", False))
            try:
                present = await self._present_alarm_ids()
            except (NotificationError, OSError) as error:
                logger.warning("Alarm inventory failed: %s", error)
                present = None
            if present is None:
                return False
            if self._private_plan or self._is_app_locked():
                managed = set(_FIXED_ALARM_IDS)
                for key in _ALARM_KEYS:
                    managed.update(await db.get_setting(key, []))
                remove = {nid for nid, channel in self._active_reminders.items()
                          if nid in managed or channel in ("trebnic_reminders", "trebnic_task_nudges", "trebnic_reading")}
                for nid, raw in self._pending_payloads.items():
                    if nid not in managed:
                        continue
                    try:
                        data = json.loads(raw or "{}")
                    except (TypeError, ValueError):
                        data = {}
                    if not isinstance(data, dict) or data.get("private") is not True:
                        remove.add(nid)
                for nid in sorted(remove):
                    if not await self._cancel_extension_notification(nid):
                        self._failed_ids.add(nid)
                    else:
                        self._pending_payloads.pop(nid, None)
                        present.discard(nid)
            self._alarm_plan = []
            self._deferred_alarms = 0
            if self._is_notifications_enabled():
                await self._schedule_android_digests(self._get_state())
            plan, self._alarm_plan = self._alarm_plan, None
            reserved = len(self._failed_ids.intersection(self._pending_payloads))
            available = max(0, _ALARM_BUDGET - reserved)
            self._deferred_alarms += max(0, len(plan) - available)
            if self._deferred_alarms:
                logger.warning("Deferred %d alarms until renewal", self._deferred_alarms)
            soon = datetime.now() + timedelta(days=1)
            self._urgent_overflow += sum(when <= soon for when, *_ in plan[available:])
            plan = plan[:available]
            if self._urgent_overflow and plan:
                when, nid, _, _ = plan[-1]
                count = self._urgent_overflow + 1
                plan[-1] = (when, nid, (nid, self._task_count_title(count), t("reminder_overflow"), when, None),
                            {"payload": {"kind": "overflow", "count": count}})
                self._deferred_alarms -= self._urgent_overflow
            await self._prune_alarms(present, keep={nid for _, nid, _, _ in plan})
            for _, _, args, kwargs in plan:
                await self._submit_alarm(*args, **kwargs)
            return not self._failed_ids and (not self._urgent_overflow or bool(plan))
        except DatabaseError as error:
            logger.warning("Alarm plan incomplete: %s", error)
            return False
        finally:
            self._alarm_receipts = {
                nid: receipt for nid, receipt in self._alarm_receipts.items() if nid in self._scheduled_ids
            }
            self._pending_payloads.clear()
            self._active_reminders.clear()
            self._alarm_plan = None
            self._dated_window = None
            self._scheduled_ids = None

    async def _present_alarm_ids(self) -> set[int]:
        native = self._flet_notifications
        pending = await native.get_pending_notifications()
        active = await native.get_active_notifications()
        ids = set()
        for items in (pending, active):
            if not isinstance(items, list):
                raise NotificationError("Invalid notification inventory")
            for item in items:
                if not isinstance(item, dict) or type(item.get("id")) is not int:
                    raise NotificationError("Invalid notification ID")
                ids.add(item["id"])
        self._active_reminders = {
            item["id"]: item.get("channel_id") for item in active
            if item.get("title") != t("reminder_private") or item.get("body") != t("unlock_to_see_details")
        }
        self._pending_payloads = {item["id"]: item.get("payload") for item in pending}
        return ids

    async def _prune_alarms(self, present: set[int], *, keep=None) -> None:
        tracked = {key: await db.get_setting(key, []) for key in _ALARM_KEYS}
        managed = _FIXED_ALARM_IDS.union(*tracked.values())
        if keep is None:
            keep = self._scheduled_ids or set()
        for nid in sorted(present.intersection(managed) - keep - self._failed_ids):
            if not await self._cancel_extension_notification(nid):
                self._failed_ids.add(nid)
        for key, ids in tracked.items():
            remaining = [nid for nid in ids if nid in keep or nid in self._failed_ids]
            if remaining != ids:
                await db.set_setting(key, remaining)

    async def _schedule_android_digests(self, state: Any) -> None:
        """Refresh seven days of dated alarms on edits and daily Android work."""
        digest_actions = [{"id": "open_tasks", "title": t("notif_action_open")}]

        async def schedule_horizon(
            base_nid: int, enabled: bool, target_time: time, builder: Callable,
        ) -> None:
            if not enabled:
                return
            first_trigger = self._next_trigger_time(target_time, state)
            for offset in range(NOTIFICATION_HORIZON_DAYS):
                trigger = first_trigger + timedelta(days=offset)
                nid = base_nid + offset * NOTIFICATION_HORIZON_STRIDE
                try:
                    built = await builder(target_date=trigger.date(), raise_on_error=True)
                except DatabaseError as error:
                    logger.warning("Cannot read digest %s: %s", nid, error)
                    self._failed_ids.add(nid)
                    continue
                if built is None:
                    continue
                title, body, style = built
                await self._plan_alarm(
                    nid, title, body, trigger, None,
                    actions=digest_actions,
                    style=style,
                )

        await schedule_horizon(
            DIGEST_NOTIFICATION_ID, state.daily_digest_enabled,
            state.daily_digest_time, self._build_morning_digest,
        )
        await schedule_horizon(
            PREVIEW_NOTIFICATION_ID, state.evening_preview_enabled,
            state.evening_preview_time, partial(self._build_evening_preview, state=state),
        )
        await schedule_horizon(
            OVERDUE_NOTIFICATION_ID, state.overdue_nudge_enabled,
            state.overdue_nudge_time, self._build_overdue_nudge,
        )
        await self._schedule_android_task_nudges(state)
        await self._schedule_custom_reminders(state)
        await self._schedule_inactivity_reminders(state)
        await self._schedule_unassigned_review(state)
        await self._reading_reminder(state, datetime.now(), schedule=True)

    async def _schedule_android_task_nudges(self, state: Any) -> None:
        """Schedule actionable per-task nudges across the Android horizon."""
        if not state.task_nudges_enabled:
            return

        first_trigger = self._next_trigger_time(state.task_nudge_time, state)
        for offset in range(NOTIFICATION_HORIZON_DAYS):
            trigger = first_trigger + timedelta(days=offset)
            target = trigger.date()
            day_base = TASK_NUDGE_NOTIFICATION_ID + offset * NOTIFICATION_HORIZON_STRIDE
            try:
                candidates = await self._load_task_nudge_candidates(target, raise_on_error=True)
            except DatabaseError as error:
                logger.warning("Cannot read task reminders for %s: %s", target, error)
                self._failed_ids.update(range(day_base, day_base + TASK_NUDGE_MAX_PER_DAY))
                self._failed_ids.add(TASK_NUDGE_SUMMARY_NOTIFICATION_ID + offset * NOTIFICATION_HORIZON_STRIDE)
                continue
            if not candidates:
                continue

            if self._is_app_locked():
                title, body, style = self._task_nudge_summary(candidates)
                await self._plan_alarm(
                    TASK_NUDGE_SUMMARY_NOTIFICATION_ID + offset * NOTIFICATION_HORIZON_STRIDE,
                    title,
                    body,
                    trigger,
                    None,
                    actions=None,
                    style=style,
                    payload={"kind": "task_nudge_summary", "target_date": target.isoformat()},
                    channel_id="trebnic_task_nudges",
                    channel_name=t("task_nudges"), channel_description=t("task_nudges_desc"),
                    group_key="trebnic_task_nudges",
                    visibility="private",
                    category="reminder",
                )
                continue

            has_summary = len(candidates) > TASK_NUDGE_MAX_PER_DAY
            group_alert_behavior = "summary" if has_summary else "all"

            for slot, task in enumerate(candidates[:TASK_NUDGE_MAX_PER_DAY]):
                title, body = self._task_nudge_text(task, target)
                await self._plan_alarm(
                    day_base + slot,
                    title,
                    body,
                    trigger,
                    task.id,
                    actions=self._task_nudge_actions(),
                    style=BigTextStyle(big_text=body) if FLET_EXTENSION_AVAILABLE else None,
                    payload=self._task_nudge_payload(task, target),
                    channel_id="trebnic_task_nudges",
                    channel_name=t("task_nudges"), channel_description=t("task_nudges_desc"),
                    group_key="trebnic_task_nudges",
                    group_alert_behavior=group_alert_behavior,
                    visibility="private",
                    category="reminder",
                )

            if has_summary:
                title, body, style = self._task_nudge_summary(candidates)
                await self._plan_alarm(
                    TASK_NUDGE_SUMMARY_NOTIFICATION_ID + offset * NOTIFICATION_HORIZON_STRIDE,
                    title,
                    body,
                    trigger,
                    None,
                    actions=[{"id": "open_tasks", "title": t("notif_action_open")}],
                    style=style,
                    payload={"kind": "task_nudge_summary", "target_date": target.isoformat()},
                    channel_id="trebnic_task_nudges",
                    channel_name=t("task_nudges"), channel_description=t("task_nudges_desc"),
                    group_key="trebnic_task_nudges",
                    set_as_group_summary=True,
                    group_alert_behavior="summary",
                    visibility="private",
                    category="reminder",
                )

    def _next_trigger_time(self, target: time, state=None) -> datetime:
        """Compute next datetime for a given time-of-day (today or tomorrow)."""
        now = datetime.now()
        allowed = self._allowed_time(datetime.combine(now.date(), target), state)
        candidate = datetime.combine(now.date(), allowed.time())
        if candidate <= now:
            candidate += timedelta(days=1)
        return candidate

    async def reschedule_digests(self) -> bool:
        """Reschedule digests after settings changes."""
        try:
            ok = await self._run_reschedule_now()
        except (DatabaseError, OSError, RuntimeError):
            self.request_reschedule("settings_retry", urgent=True)
            raise
        if not ok:
            self.request_reschedule("settings_retry", urgent=True)
        return ok

    async def send_overdue_digest_now(self) -> OverdueDigestResult:
        """Report whether there were overdue tasks and the backend accepted their digest."""
        if self._backend == NotificationBackend.NONE:
            return OverdueDigestResult.FAILED
        try:
            built = await self._build_overdue_nudge(raise_on_error=True)
        except DatabaseError:
            logger.exception("Could not load overdue tasks")
            return OverdueDigestResult.FAILED
        if built is None:
            return OverdueDigestResult.EMPTY
        if self._backend == NotificationBackend.FLET_EXTENSION and self._flet_notifications is not None:
            try:
                if not await self._flet_notifications.are_notifications_enabled():
                    return OverdueDigestResult.FAILED
                channels = await self._flet_notifications.get_notification_channels()
                if any(c["id"] == "trebnic_reminders" and c["importance"] == 0 for c in channels):
                    return OverdueDigestResult.FAILED
            except NotificationError:
                logger.exception("Could not check notification settings")
                return OverdueDigestResult.FAILED
        title, body, style = built
        digest_actions = [{"id": "open_tasks", "title": t("notif_action_open")}]
        sent = await self._deliver_immediate(title, body, actions=digest_actions, style=style)
        return OverdueDigestResult.SENT if sent else OverdueDigestResult.FAILED

    async def show_immediate(
        self,
        title: str,
        body: str,
        task_id: Optional[int] = None,
        payload: Optional[Dict[str, Any]] = None,
        *,
        actions: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        if not self._is_notifications_enabled():
            return
        if self._is_in_quiet_hours():
            logger.info("Skipping immediate notification - in quiet hours")
            return
        if not await self._deliver_immediate(title, body, task_id, actions=actions, payload=payload):
            return
        event_bus.emit(AppEvent.NOTIFICATION_FIRED, {
            "task_id": task_id,
            "ntype": "immediate",
            "payload": payload,
        })

    # ── Notification delivery ─────────────────────────────────────────

    async def _deliver_immediate(
        self,
        title: str,
        body: str,
        task_id: Optional[int] = None,
        *,
        actions: Optional[List[Dict[str, Any]]] = None,
        style: Optional[Any] = None,
        payload: Optional[Dict[str, Any]] = None,
        notification_id: Optional[int] = None,
        channel_id: str = "trebnic_reminders",
        channel_name: Optional[str] = None,
        channel_description: Optional[str] = None,
        group_key: str = "trebnic_tasks",
        set_as_group_summary: bool = False,
        group_alert_behavior: str = "all",
        visibility: Optional[str] = None,
        category: Optional[str] = None,
    ) -> bool:
        """Report immediate delivery after applying privacy settings."""
        payload_kind = payload.get("kind") if payload else None
        if self._is_app_locked() and payload_kind != "task_nudge_summary":
            title = t("task_reminder")
            body = t("unlock_to_see_details")
            actions = None
            style = None

        if self._backend == NotificationBackend.PLYER:
            return await self._deliver_plyer_notification(title, body)
        elif self._backend == NotificationBackend.FLET_EXTENSION:
            return await self._deliver_extension_notification(
                title,
                body,
                task_id,
                actions=actions,
                style=style,
                payload=payload,
                notification_id=notification_id,
                channel_id=channel_id,
                channel_name=channel_name,
                channel_description=channel_description,
                group_key=group_key,
                set_as_group_summary=set_as_group_summary,
                group_alert_behavior=group_alert_behavior,
                visibility=visibility,
                category=category,
            )
        return False

    def set_lock_state_provider(self, provider: Callable[[], bool]) -> None:
        self._lock_state_provider = provider
        self.request_reschedule("auth_initialized", urgent=True)

    def _is_app_locked(self) -> bool:
        if self._lock_state_provider is not None:
            return self._lock_state_provider()
        crypto = registry.get(Services.CRYPTO)
        if crypto is None:
            return False
        if crypto.is_available:
            return getattr(crypto, "protection_enabled", True) and not crypto.is_unlocked
        return False

    async def _deliver_extension_notification(
        self,
        title: str,
        body: str,
        task_id: Optional[int] = None,
        *,
        actions: Optional[List[Dict[str, Any]]] = None,
        style: Optional[Any] = None,
        payload: Optional[Dict[str, Any]] = None,
        channel_id: str = "trebnic_reminders",
        channel_name: Optional[str] = None,
        channel_description: Optional[str] = None,
        importance: str = "high",
        notification_id: Optional[int] = None,
        group_key: str = "trebnic_tasks",
        set_as_group_summary: bool = False,
        group_alert_behavior: str = "all",
        visibility: Optional[str] = None,
        category: Optional[str] = None,
    ) -> bool:
        if self._flet_notifications is None:
            return False
        try:
            nid = notification_id if notification_id else (task_id if task_id else abs(hash(title)) % 100000)
            payload_str = self._encode_payload(task_id, payload)
            effective_style = style
            if effective_style is None and FLET_EXTENSION_AVAILABLE:
                effective_style = BigTextStyle(big_text=body)
            kwargs: Dict[str, Any] = {
                "notification_id": nid,
                "title": title,
                "body": body,
                "payload": payload_str,
                "channel_id": channel_id,
                "channel_name": channel_name or t("notification_reminders_channel"),
                "channel_description": channel_description or t("notification_reminders_desc"),
                "importance": importance,
                "group_key": group_key,
                "set_as_group_summary": set_as_group_summary,
                "group_alert_behavior": group_alert_behavior,
                "color": "#4a9eff",
            }
            if effective_style is not None:
                kwargs["style"] = effective_style
            if visibility:
                kwargs["visibility"] = visibility
            if category:
                kwargs["category"] = category
            if actions:
                kwargs["actions"] = actions
            result = await self._flet_notifications.show_notification(**kwargs)
            success = str(result).lower() == "ok"
            if success and self._is_app_locked() and body != t("unlock_to_see_details"):
                if not await self._cancel_extension_notification(nid):
                    self.request_reschedule("locked_delivery", urgent=True)
                return False
            logger.warning(f"[NOTIF] show_notification: id={nid}, success={success}")
            return success
        except NotificationError as e:
            logger.error(f"[NOTIF] show_notification failed: {e}")
            return False

    async def _plan_alarm(self, *args, **kwargs):
        if self._alarm_plan is None:
            return await self._submit_alarm(*args, **kwargs)
        nid = args[0] if args else kwargs["notification_id"]
        when = args[3] if len(args) > 3 else kwargs["scheduled_time"]
        insort(self._alarm_plan, (when, nid, args, kwargs), key=lambda item: item[0])
        if len(self._alarm_plan) > _ALARM_BUDGET:
            removed = self._alarm_plan.pop()
            self._urgent_overflow += int(removed[0] <= datetime.now() + timedelta(days=1))
            self._deferred_alarms += 1

    async def _submit_alarm(self, *args, reading_trigger=None, **kwargs) -> bool:
        notification_id = args[0] if args else kwargs["notification_id"]
        try:
            crypto = registry.get(Services.CRYPTO)
            if self._private_plan or getattr(crypto, "protection_enabled", False) or self._is_app_locked():
                when = args[3] if len(args) > 3 else kwargs["scheduled_time"]
                args = (notification_id, t("reminder_private"), t("unlock_to_see_details"), when, None)
                kwargs = dict(visibility="secret", category="reminder", payload={"private": True},
                              schedule_mode=kwargs.get("schedule_mode", "inexact_allow_while_idle"))
            if self._exact_denied and kwargs.get("schedule_mode") == "exact_allow_while_idle":
                kwargs["schedule_mode"] = "inexact_allow_while_idle"
            ok = await self._schedule_extension_notification(*args, **kwargs)
        except OSError as error:
            logger.error("Alarm transport failed for %s: %s", notification_id, error)
            ok = False
        if self._scheduled_ids is not None:
            (self._scheduled_ids if ok else self._failed_ids).add(notification_id)
        if ok and reading_trigger is not None:
            await db.set_setting("reading_suggestion_at", reading_trigger.isoformat())
        return ok

    async def _schedule_extension_notification(
        self,
        notification_id: int,
        title: str,
        body: str,
        scheduled_time: datetime,
        task_id: Optional[int],
        *,
        match_date_time_components: Optional[str] = None,
        schedule_mode: str = "inexact_allow_while_idle",
        actions: Optional[List[Dict[str, Any]]] = None,
        style: Optional[Any] = None,
        payload: Optional[Dict[str, Any]] = None,
        channel_id: str = "trebnic_reminders",
        channel_name: Optional[str] = None,
        channel_description: Optional[str] = None,
        group_key: str = "trebnic_tasks",
        set_as_group_summary: bool = False,
        group_alert_behavior: str = "all",
        visibility: Optional[str] = None,
        category: Optional[str] = None,
    ) -> bool:
        if self._flet_notifications is None:
            return False
        try:
            payload_str = self._encode_payload(task_id, payload)
            effective_style = style
            if effective_style is None and FLET_EXTENSION_AVAILABLE:
                effective_style = BigTextStyle(big_text=body)
            kwargs: Dict[str, Any] = {
                "notification_id": notification_id,
                "title": title,
                "body": body,
                "scheduled_time": scheduled_time,
                "payload": payload_str,
                "channel_id": channel_id,
                "channel_name": channel_name or t("notification_reminders_channel"),
                "channel_description": channel_description or t("notification_reminders_desc"),
                "schedule_mode": schedule_mode,
                "group_key": group_key,
                "set_as_group_summary": set_as_group_summary,
                "group_alert_behavior": group_alert_behavior,
                "color": "#4a9eff",
            }
            if effective_style is not None:
                kwargs["style"] = effective_style
            if visibility:
                kwargs["visibility"] = visibility
            if category:
                kwargs["category"] = category
            if match_date_time_components:
                kwargs["match_date_time_components"] = match_date_time_components
            if actions:
                kwargs["actions"] = actions
            receipt = None
            previous = self._alarm_receipts.pop(notification_id, None)
            if self._scheduled_ids is not None and schedule_mode == "inexact_allow_while_idle":
                data = json.loads(payload_str)
                token = data.pop("action_token", None)
                spec = dict(kwargs, payload=data, scheduled_time=scheduled_time.timestamp(),
                            style=effective_style.to_dict() if effective_style else None)
                digest = sha256(json.dumps(spec, sort_keys=True).encode()).digest()
                pending = self._pending_payloads.get(notification_id)
                if pending and previous == (digest, pending):
                    self._alarm_receipts[notification_id] = previous
                    return True
                if not token:
                    kwargs["payload"] = json.dumps(dict(data, plan_id=uuid4().hex))
                receipt = (digest, kwargs["payload"])
            result = await self._flet_notifications.schedule_notification(**kwargs)
            if str(result).lower() != "ok":
                logger.warning("Alarm %s rejected: %s", notification_id, result)
                return False
            if receipt is not None:
                self._alarm_receipts[notification_id] = receipt
            return True
        except NotificationError as e:
            logger.error(f"[NOTIF] schedule_notification failed: {e}")
            if schedule_mode == "exact_allow_while_idle" and any(reason in str(e).lower() for reason in (
                "exact_alarms_not_permitted", "schedule_exact_alarm", "exact alarms are not permitted",
                "permission denied", "exact alarm permission",
            )):
                self._exact_denied = True
                return await self._submit_alarm(
                    notification_id, title, body, scheduled_time, task_id,
                    match_date_time_components=match_date_time_components,
                    schedule_mode="inexact_allow_while_idle", actions=actions, style=style, payload=payload,
                    channel_id=channel_id, channel_name=channel_name, channel_description=channel_description,
                    group_key=group_key, set_as_group_summary=set_as_group_summary,
                    group_alert_behavior=group_alert_behavior, visibility=visibility, category=category,
                )
            return False

    async def _cancel_extension_notification(self, notification_id: int) -> bool:
        self._alarm_receipts.pop(notification_id, None)
        if self._flet_notifications is None:
            return False
        try:
            await self._flet_notifications.cancel(notification_id)
            return True
        except (NotificationError, OSError) as error:
            logger.error("Alarm cancellation failed for %s: %s", notification_id, error)
            return False

    async def _deliver_plyer_notification(self, title: str, body: str) -> bool:
        if not PLYER_AVAILABLE:
            return False
        try:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(
                None,
                lambda: plyer_notification.notify(
                    title=title,
                    message=body,
                    app_name="Trebnic",
                    timeout=10,
                )
            )
            return True
        except (OSError, RuntimeError) as e:
            logger.error(f"Error showing plyer notification: {e}")
            return False

    @staticmethod
    def _encode_payload(task_id, payload) -> str:
        data = {"task_id": task_id, **(payload or {})}
        if task_id is not None:
            data["data_generation"] = db.data_generation
            if data.get("kind") == "reading" or ("due_date" in data and data.get("kind") in ("task_nudge", "inactivity")):
                data["action_token"] = uuid4().hex
        return json.dumps(data)

    async def handle_task_notification_action(self, action_id: str, task_id: Optional[int], generation: int, payload=None) -> str:
        """Apply actions to their original dataset."""
        from database.helpers import LockedDataWriteError
        from services.notification_actions import ACTIONS, apply_task_action

        if action_id not in ACTIONS:
            return "unsupported"
        if task_id is None:
            return "missing"
        if self._is_app_locked():
            return "locked"
        if not isinstance(payload, dict) or payload.get("task_id") != task_id or payload.get("data_generation") != generation:
            result = "noop"
        else:
            try:
                result = await apply_task_action(action_id, payload, live=True, foreground=True)
            except LockedDataWriteError:
                if not self._is_app_locked():
                    raise
                return "locked"
        if result != "locked":
            self.request_reschedule("notification_action", urgent=True)
        return result

    async def _on_notification_tapped(self, e: Any) -> None:
        outer = json.loads(e.data)
        payload = json.loads(outer.get("payload") or "{}")
        await event_bus.deliver(AppEvent.NOTIFICATION_TAPPED, {
            "event_id": outer.get("event_id"),
            "task_id": payload.get("task_id"),
            "payload": payload,
            "action_id": outer.get("action_id"),
        })

    async def replay_pending_actions(self) -> None:
        if self._flet_notifications is not None:
            try:
                await self._flet_notifications.replay_notifications()
            except (NotificationError, OSError, RuntimeError) as error:
                logger.warning("Notification replay deferred (%s)", type(error).__name__)

    # ── Cleanup ───────────────────────────────────────────────────────

    async def cleanup(self) -> None:
        logger.info("Cleaning up notification service")
        self.stop_scheduler()
        self._flet_notifications = None
        self._lock_state_provider = None

    # ── Utility ───────────────────────────────────────────────────────

    def _is_notifications_enabled(self) -> bool:
        state = self._get_state() if self._get_state else None
        return state is not None and state.notifications_enabled

    def _is_in_quiet_hours(self) -> bool:
        state = self._get_state() if self._get_state else None
        now = datetime.now()
        return self._allowed_time(now, state) != now

    @property
    def backend(self) -> NotificationBackend:
        return self._backend

    @property
    def is_available(self) -> bool:
        return self._backend != NotificationBackend.NONE

    @property
    def is_running(self) -> bool:
        return self._running

    async def test_notification(self, title: str, body: str) -> bool:
        logger.warning(f"[NOTIF] test_notification: backend={self._backend.value}")
        if self._backend == NotificationBackend.FLET_EXTENSION:
            perm = await self.request_permission()
            logger.warning(f"[NOTIF] test_notification: permission result={perm}")
            if perm == PermissionResult.DENIED:
                return False

        result = False
        if self._backend == NotificationBackend.PLYER:
            result = await self._deliver_plyer_notification(title, body)
        elif self._backend == NotificationBackend.FLET_EXTENSION:
            result = await self._deliver_extension_notification(title, body, None)
        logger.warning(f"[NOTIF] test_notification: delivery result={result}")
        return result

    @classmethod
    def reset_instance(cls) -> None:
        with cls._instance_lock:
            if cls._instance is not None:
                cls._instance.stop_scheduler()
                cls._instance._initialized = False
                cls._instance = None


notification_service = NotificationService()
