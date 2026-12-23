from bisect import insort
from hashlib import sha256
import json
import logging
from uuid import uuid4
from datetime import datetime, timedelta, time
from functools import partial
from typing import Any, Callable, Dict, List, Optional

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
)
from database import db, DatabaseError
from database.helpers import ALARM_GENERATION_SETTING
from i18n import t
from registry import registry, Services

from services.notification_backends import NotificationBackend, FLET_EXTENSION_AVAILABLE
if FLET_EXTENSION_AVAILABLE:
    from services.notification_backends import NotificationError, BigTextStyle

logger = logging.getLogger(__name__)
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


class AndroidNotifications:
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
