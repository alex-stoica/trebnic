"""Shared assistant operations on Trebnic data."""
import asyncio
from contextlib import aclosing
from dataclasses import asdict
from datetime import date, datetime, timedelta
from typing import Any, Dict, Optional

from config import RecurrenceFrequency
from database import db
from formatters import TimeFormatter
from i18n import format_date, t
from models.entities import AppState, Task, TimeEntry
from services.assistant_catalog import validate_arguments
from services.recurrence import RecurrenceRule
from services.stats import stats_service


def _schedule(task):
    return {"due_date": task.due_date.isoformat() if task.due_date else None, "recurrent": task.recurrent, "recurrence": {
        "frequency": task.recurrence_frequency.value,
        "interval": task.recurrence_interval,
        "weekdays": task.recurrence_weekdays,
        "from_completion": task.recurrence_from_completion,
        "until": task.recurrence_end_date.isoformat() if task.recurrence_end_date else None,
    } if task.recurrent else None}


def _parse_date(s: Optional[str]) -> Optional[date]:
    """Parse a YYYY-MM-DD string to a date, or None."""
    if not s:
        return None
    return date.fromisoformat(s)


def _repeat_rule(args):
    return RecurrenceRule(RecurrenceFrequency(args["frequency"]), args.get("interval", 1),
                          tuple(args.get("weekdays", ())), args.get("from_completion", False),
                          _parse_date(args.get("until")))


def _resolve_when(args: Dict[str, Any]) -> Optional[datetime]:
    """When work ended: explicit ended_at (ISO) wins, else days_ago, else now (None)."""
    raw = args.get("ended_at")
    if raw:
        try:
            ended_at = datetime.fromisoformat(raw)
        except ValueError:
            raise ValueError("Invalid ended_at") from None
        return ended_at.astimezone().replace(tzinfo=None) if ended_at.tzinfo else ended_at
    days_ago = args.get("days_ago", 0) or 0
    now = datetime.now()
    if days_ago >= now.toordinal():
        raise ValueError("Invalid days_ago")
    return now - timedelta(days=days_ago) if days_ago else None


def _task_summary(task):
    return {"id": task.id, "title": task.title, "project_id": task.project_id,
            "estimated_minutes": task.estimated_seconds / 60, "spent_minutes": task.spent_seconds / 60,
            "is_draft": task.is_draft, "is_failed": task.is_failed, **_schedule(task)}


def _time_entry_summary(entry: Any) -> Dict[str, Any]:
    """Produce a compact JSON-friendly summary of a time entry."""
    result: Dict[str, Any] = {
        "id": entry.id,
        "start_time": entry.start_time.isoformat(),
        "duration_seconds": entry.duration_seconds,
        "duration_minutes": entry.duration_seconds / 60,
    }
    if entry.end_time:
        result["end_time"] = entry.end_time.isoformat()
    else:
        result["running"] = True
    return result


class AssistantCommands:
    def __init__(self, api):
        self._api = api
        self.lock = asyncio.Lock()

    async def run(self, name, args, state, *, check=None):
        async with self.lock:
            if check:
                check()
            return await self.dispatch(name, args, state)

    async def dispatch(
        self,
        name: str,
        args: Dict[str, Any],
        state: AppState,
    ) -> tuple[dict, Optional[dict]]:
        validate_arguments(name, args)
        project_id = args.get("project_id")
        if project_id is not None and not state.get_project_by_id(project_id):
            raise ValueError("Project not found")
        if name == "get_project_tasks":
            return await self._project_tasks(args), None
        if name == "add_task_note":
            task = await _resolve_task(state, args["task_id"])
            note = args["note"].strip()
            await self._api.add_task_note(task, note)
            return {"task_id": task.id, "note": note}, {"action_key": "task_note_appended", "detail": task.title}

        if name == "add_task":
            due = _parse_date(args.get("due_date"))
            est = args.get("estimated_minutes", 15)
            task = await self._api.add_task(
                title=args["title"].strip(),
                project_id=args.get("project_id"),
                estimated_seconds=est * 60,
                due_date=due,
                recurrence=_repeat_rule(args) if "frequency" in args else None,
            )
            return (
                _task_summary(task),
                {"action_key": "task_created_chat", "detail": task.title},
            )

        if name == "complete_task":
            task = await _resolve_task(state, args["task_id"])
            row = await db.load_task_by_id(task.id)
            if row and row.get("is_done"):
                return {"completed": task.title}, None
            dur = args.get("duration_minutes", 0) * 60
            ended = _resolve_when(args)
            await self._api.complete_task(task, duration_seconds=dur, ended_at=ended)
            return (
                {"completed": task.title},
                {"action_key": "task_completed_chat", "detail": task.title},
            )

        if name == "delete_task":
            task = await _resolve_task(state, args["task_id"])
            title = task.title
            await self._api.delete_task(task)
            return (
                {"deleted": title},
                {"action_key": "task_deleted_chat", "detail": title},
            )

        if name == "rename_task":
            task = await _resolve_task(state, args["task_id"])
            old = task.title
            await self._api.rename_task(task, args["new_title"])
            return (
                {"renamed": old, "new_title": args["new_title"]},
                {
                    "action_key": "task_renamed_chat",
                    "detail": f"{old} → {args['new_title']}",
                },
            )

        if name == "postpone_task":
            task = await _resolve_task(state, args["task_id"])
            nd = await self._api.postpone_task(task)
            if nd is None:
                return {"unchanged": t("reading_without_deadline")}, None
            return (
                {
                    "postponed": task.title,
                    "new_due_date": nd.isoformat(),
                },
                {
                    "action_key": "task_postponed_chat",
                    "detail": f"{task.title} → {format_date(nd, '%b %d, %Y')}",
                },
            )

        if name == "set_due_date":
            task = await _resolve_task(state, args["task_id"])
            due = _parse_date(args.get("due_date"))
            await self._api.set_due_date(task, due)
            label = format_date(due, "%b %d, %Y") if due else t("none_date")
            return (
                {"task": task.title, "due_date": due.isoformat() if due else None},
                {"action_key": "due_updated_chat", "detail": f"{task.title} → {label}"},
            )

        if name == "assign_project":
            task = await _resolve_task(state, args["task_id"])
            pid = args.get("project_id")
            await self._api.assign_project(task, pid)
            proj = state.get_project_by_id(pid)
            return (
                {"task": task.title, "project": proj.name if proj else "none"},
                {
                    "action_key": "project_updated_chat",
                    "detail": f"{task.title} → {proj.name if proj else t('no_project')}",
                },
            )

        if name == "save_daily_note":
            note_date = date.fromisoformat(args["date"])
            note = await self._api.save_daily_note(note_date, args["content"])
            return (
                {
                    "saved": note.date.isoformat(),
                    "length": len(note.content),
                },
                {
                    "action_key": "daily_note_saved",
                    "detail": format_date(note.date, "%b %d, %Y"),
                },
            )

        if name == "get_recent_notes":
            notes = await self._api.get_recent_notes(
                limit=args.get("limit", 30),
            )
            return {
                "notes": notes, "count": len(notes),
            }, None

        if name == "get_tasks":
            offset, limit = args.get("offset", 0), args.get("limit", 100)
            tasks, total = await self._api.get_tasks_page(
                offset=offset, limit=limit,
                project_id=args.get("project_id", ...),
                due_before=_parse_date(args.get("due_before")),
                due_after=_parse_date(args.get("due_after")),
            )
            sums = [_task_summary(tk) for tk in tasks]
            return {"tasks": sums, "count": total, "device_time": datetime.now().astimezone().isoformat(),
                    "next_offset": offset + limit if offset + limit < total else None}, None

        if name == "get_done_tasks":
            tasks = await self._api.get_done_tasks(
                project_id=args.get("project_id", ...),
                limit=args.get("limit", 50),
                due_before=_parse_date(args.get("due_before")), due_after=_parse_date(args.get("due_after")),
            )
            sums = [_task_summary(tk) for tk in tasks]
            return {"tasks": sums, "count": len(sums)}, None

        if name == "get_projects":
            projects = [
                {
                    "id": p.id, "name": p.name,
                    "icon": p.icon, "color": p.color,
                }
                for p in state.projects
            ]
            return {"projects": projects}, None

        if name == "create_project":
            proj = await self._api.create_project(
                name=args["name"],
                icon=args.get("icon", "📁"),
                color=args.get("color", "#2196f3"),
            )
            return (
                {
                    "id": proj.id, "name": proj.name,
                    "icon": proj.icon, "color": proj.color,
                },
                {
                    "action_key": "project_created_chat",
                    "detail": f"📁 {proj.name}",
                },
            )

        if name in ("set_recurrence", "clear_recurrence"):
            task = await _resolve_task(state, args["task_id"])
            row = await db.load_task_by_id(task.id)
            if task.is_draft or (row and row.get("is_done")):
                raise ValueError("Recurrence can only be changed on pending tasks")

        if name == "set_recurrence":
            rule = _repeat_rule(args)
            await self._api.set_recurrence(
                task=task, frequency=rule.frequency, interval=rule.interval,
                weekdays=list(rule.weekdays), from_completion=rule.from_completion, until=rule.until,
            )
            return (
                {
                    "recurrence_set": task.title, **_schedule(task),
                    "frequency": args["frequency"],
                },
                {"action_key": "recurrence_set_chat", "detail": task.title},
            )

        if name == "clear_recurrence":
            await self._api.clear_recurrence(task)
            return (
                {"recurrence_cleared": task.title, **_schedule(task)},
                {"action_key": "recurrence_cleared_chat", "detail": task.title},
            )

        if name == "get_time_entries":
            task = await _resolve_task(state, args["task_id"])
            offset = args.get("offset", 0)
            end = offset + args.get("limit", 100)
            entries = []
            count = total_seconds = 0
            async with aclosing(db.iter_time_entries_for_task(task.id)) as rows:
                async for row in rows:
                    entry = TimeEntry.from_dict(row)
                    total_seconds += entry.duration_seconds
                    if offset <= count < end:
                        entries.append(_time_entry_summary(entry))
                    count += 1
            return {
                "task": task.title,
                "entries": entries,
                "count": count,
                "next_offset": end if end < count else None,
                "total_seconds": total_seconds,
                "total_minutes": total_seconds / 60,
            }, None

        if name == "log_time":
            task = await _resolve_task(state, args["task_id"])
            if "duration_minutes" in args and "duration" not in args and "unit" not in args:
                minutes = args["duration_minutes"]
            elif "duration" in args and "unit" in args and "duration_minutes" not in args:
                minutes = args["duration"] * (60 if args["unit"] == "hours" else 1)
            else:
                raise ValueError("Supply duration_minutes or duration and unit")
            if not 0 < minutes <= 10080 or round(minutes * 60) < 1:
                raise ValueError("Duration must be between one second and seven days")
            dur = round(minutes * 60)
            ended = _resolve_when(args)
            entry = await self._api.log_time(task, duration_seconds=dur, ended_at=ended)
            return (
                {
                    "task": task.title,
                    "entry_id": entry.id, "logged_minutes": dur / 60,
                    "logged_seconds": dur, "spent_minutes": task.spent_seconds / 60,
                    "total_spent_minutes": task.spent_seconds / 60,
                },
                {
                    "action_key": "time_logged_chat",
                    "detail": f"{task.title} +{TimeFormatter.seconds_to_display(dur)}",
                },
            )

        if name == "add_draft":
            est = args.get("estimated_minutes", 15)
            task = await self._api.add_draft(
                title=args["title"].strip(),
                project_id=args.get("project_id"),
                estimated_seconds=est * 60,
            )
            return (
                _task_summary(task),
                {"action_key": "draft_created_chat", "detail": task.title},
            )

        if name == "get_drafts":
            drafts = await self._api.get_drafts()
            sums = [_task_summary(tk) for tk in drafts]
            return {"drafts": sums, "count": len(sums)}, None

        if name == "publish_draft":
            task_id = args["task_id"]
            drafts = await self._api.get_drafts()
            task = next((d for d in drafts if d.id == task_id), None)
            if not task:
                raise ValueError(f"Draft {task_id} not found")
            await self._api.publish_draft(task)
            return (
                {"published": task.title, "due_date": task.due_date.isoformat()},
                {"action_key": "draft_published_chat", "detail": task.title},
            )

        if name == "get_stats":
            await self._api._svc.task.ensure_history()
            days = args.get("days", 7)
            time_entries = await db.load_time_entries()

            overall = stats_service.calculate_overall_stats(
                state.tasks, state.done_tasks, time_entries,
            )
            streak = stats_service.calculate_completion_streak(state.done_tasks)
            daily = stats_service.calculate_daily_stats(
                time_entries, state.done_tasks, state.tasks, days=days,
            )
            project_stats = stats_service.calculate_project_stats(
                state.tasks, state.done_tasks, state.projects,
            )

            result = {
                "overall": {
                    "tasks_completed": overall.total_tasks_completed,
                    "tasks_pending": overall.total_tasks_pending,
                    "total_time_tracked_minutes": overall.total_time_tracked_seconds / 60,
                    "avg_estimation_accuracy_percent": round(overall.avg_estimation_accuracy, 1),
                    "longest_streak_days": streak,
                    "outcomes": asdict(overall.outcomes),
                },
                "daily": [
                    {
                        "date": ds.date.isoformat(),
                        "tracked_minutes": ds.tracked_seconds / 60,
                        "tasks_completed": ds.tasks_completed,
                    }
                    for ds in daily
                ],
                "by_project": [
                    {
                        "project": ps.project_name,
                        "tracked_minutes": ps.tracked_seconds / 60,
                        "completed": ps.tasks_completed,
                        "pending": ps.tasks_pending,
                    }
                    for ps in project_stats
                ],
            }
            return result, None

        raise ValueError(f"Unknown tool: {name}")

    async def _project_tasks(self, args):
        project_id = args["project_id"]
        status = args.get("status", "all")
        offset, limit = args.get("offset", 0), args.get("limit", 100)
        rows = await db.load_tasks_filtered(is_done=None if status == "all" else status == "completed",
                                            project_ids=[project_id] if project_id is not None else None,
                                            unassigned_only=project_id is None)
        return {"project_id": project_id, "total": len(rows),
                "next_offset": offset + limit if offset + limit < len(rows) else None,
                "tasks": [dict(_task_summary(Task.from_dict(r)), is_done=bool(r["is_done"]))
                          for r in rows[offset:offset + limit]]}


async def _resolve_task(state: AppState, task_id: int) -> Task:
    """Find a task by ID from state, falling back to DB if not in memory."""
    task = state.get_task_by_id(task_id)
    if task:
        return task
    row = await db.load_task_by_id(task_id)
    if row:
        return Task.from_dict(row)
    raise ValueError(f"Task {task_id} not found")
