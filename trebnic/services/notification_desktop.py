import asyncio
import logging
from datetime import datetime, time
from functools import partial
from typing import Any, Callable

from config import (
    INACTIVITY_NOTIFICATION_ID,
    UNASSIGNED_REVIEW_NOTIFICATION_ID,
)
from database import db, DatabaseError
from i18n import t

from services.notification_backends import PLYER_AVAILABLE
if PLYER_AVAILABLE:
    from services.notification_backends import plyer_notification

logger = logging.getLogger(__name__)
SCHEDULER_INTERVAL_SECONDS = 60


class DesktopNotifications:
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
