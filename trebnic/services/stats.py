import json
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from typing import List, Optional, Dict, Any

from models.entities import Task, Project


@dataclass
class DailyStats:
    """Stats for a single day."""
    date: date
    tracked_seconds: int
    estimated_done_seconds: int  # Estimated time for completed tasks
    estimated_pending_seconds: int  # Estimated time for pending tasks
    tasks_completed: int


@dataclass
class ProjectStats:
    """Stats for a single project."""
    project_id: Optional[str]
    project_name: str
    tracked_seconds: int
    tasks_completed: int
    tasks_pending: int


@dataclass
class EstimateDifference:
    count: int
    mean_seconds: float
    mean_percent: float


@dataclass
class TaskRecord:
    task_id: Optional[int]
    title: str
    estimated_seconds: int
    spent_seconds: int


@dataclass
class OutcomeStats:
    failed: int
    success_percent: Optional[float]
    average_delay_days: Optional[float]
    dated_completions: int
    comparable_estimates: int
    exact_estimates: int
    underestimated: EstimateDifference
    overestimated: EstimateDifference
    largest_completed_estimate: Optional[TaskRecord]
    largest_failed_estimate: Optional[TaskRecord]
    most_work_completed: Optional[TaskRecord]
    most_work_failed: Optional[TaskRecord]


@dataclass
class OverallStats:
    """Overall user statistics."""
    total_tasks_completed: int
    total_tasks_pending: int
    total_time_tracked_seconds: int
    avg_estimation_accuracy: float  # percentage: actual/estimated * 100
    tasks_with_estimates: int
    outcomes: OutcomeStats


def _estimate(task: Task) -> int:
    return task.estimated_seconds if task.initial_estimated_seconds is None else task.initial_estimated_seconds


def _difference(gaps: list[tuple[int, int]]) -> EstimateDifference:
    if not gaps:
        return EstimateDifference(0, 0, 0)
    return EstimateDifference(len(gaps), sum(gap for gap, _ in gaps) / len(gaps),
                              sum(100 * gap / estimate for gap, estimate in gaps) / len(gaps))


def _largest(tasks, measure) -> Optional[TaskRecord]:
    task = max((t for t in tasks if measure(t) > 0),
               key=lambda t: (measure(t), -(t.id or 0)), default=None)
    return TaskRecord(task.id, task.title, _estimate(task), task.spent_seconds) if task else None


def _outcomes(completed, failed) -> OutcomeStats:
    under, over, delays = [], [], []
    exact = 0
    for task in completed:
        if task.completed_at and task.due_date:
            delays.append(max(0, (task.completed_at.date() - task.due_date).days))
        estimate = _estimate(task)
        if estimate <= 0 or task.spent_seconds <= 0:
            continue
        gap = task.spent_seconds - estimate
        if gap > 0:
            under.append((gap, estimate))
        elif gap < 0:
            over.append((-gap, estimate))
        else:
            exact += 1
    closed = len(completed) + len(failed)
    return OutcomeStats(
        failed=len(failed), success_percent=100 * len(completed) / closed if closed else None,
        average_delay_days=sum(delays) / len(delays) if delays else None, dated_completions=len(delays),
        comparable_estimates=len(under) + len(over) + exact, exact_estimates=exact,
        underestimated=_difference(under), overestimated=_difference(over),
        largest_completed_estimate=_largest(completed, _estimate), largest_failed_estimate=_largest(failed, _estimate),
        most_work_completed=_largest(completed, lambda t: t.spent_seconds),
        most_work_failed=_largest(failed, lambda t: t.spent_seconds),
    )


def _completion_day(task: Task) -> Optional[date]:
    """The day a task counts as completed: completed_at, else due_date (legacy)."""
    if getattr(task, "completed_at", None) is not None:
        return task.completed_at.date()
    return task.due_date


def _split_seconds_by_day(start_dt: datetime, end_dt: datetime) -> Dict[date, int]:
    """Allocate an entry's seconds to each local calendar day its span covers.

    Handles past-dated and midnight-crossing entries. Invalid/zero spans yield {}.
    """
    if end_dt <= start_dt:
        return {}
    result: Dict[date, int] = {}
    cursor = start_dt
    while cursor < end_dt:
        day_end = datetime.combine(cursor.date() + timedelta(days=1), datetime.min.time())
        chunk_end = min(day_end, end_dt)
        result[cursor.date()] = result.get(cursor.date(), 0) + int((chunk_end - cursor).total_seconds())
        cursor = chunk_end
    return result


class StatsService:
    """Service for calculating user statistics."""

    def calculate_overall_stats(
        self,
        tasks: List[Task],
        done_tasks: List[Task],
        time_entries: List[Dict],
    ) -> OverallStats:
        """Calculate overall statistics across all tasks."""
        failed = [task for task in done_tasks if task.is_failed and not task.is_draft]
        done_tasks = [task for task in done_tasks if not task.is_failed and not task.is_draft]
        total_completed = len(done_tasks)
        total_pending = len(tasks)

        # Calculate total time tracked from time entries
        total_tracked = 0
        for entry in time_entries:
            start = entry.get("start_time")
            end = entry.get("end_time")
            if start and end:
                start_dt = datetime.fromisoformat(start) if isinstance(start, str) else start
                end_dt = datetime.fromisoformat(end) if isinstance(end, str) else end
                secs = int((end_dt - start_dt).total_seconds())
                if secs > 0:  # ignore zero/negative spans so totals can't be reduced
                    total_tracked += secs

        # Calculate estimation accuracy from COMPLETED tasks only
        # Only consider done tasks that have both estimation and tracked time
        done_with_estimation = [t for t in done_tasks if t.estimated_seconds > 0]
        done_with_both = [t for t in done_with_estimation if t.spent_seconds > 0]

        if done_with_both:
            accuracies = []
            for t in done_with_both:
                # Accuracy as percentage: 100% means exact match
                # >100% means took longer, <100% means faster
                accuracy = (t.spent_seconds / t.estimated_seconds) * 100
                accuracies.append(accuracy)
            avg_accuracy = sum(accuracies) / len(accuracies)
        else:
            avg_accuracy = 0.0

        # Count tasks with estimates for display
        all_tasks = tasks + done_tasks
        tasks_with_estimation = [t for t in all_tasks if t.estimated_seconds > 0]

        return OverallStats(
            total_tasks_completed=total_completed,
            total_tasks_pending=total_pending,
            total_time_tracked_seconds=total_tracked,
            avg_estimation_accuracy=avg_accuracy,
            tasks_with_estimates=len(tasks_with_estimation),
            outcomes=_outcomes(done_tasks, failed),
        )

    def calculate_daily_stats(
        self,
        time_entries: List[Dict],
        done_tasks: List[Task],
        tasks: Optional[List[Task]] = None,
        days: int = 7,
        start_date: Optional[date] = None,
    ) -> List[DailyStats]:
        """Calculate stats for each day in a range.

        Args:
            time_entries: List of time entry dicts
            done_tasks: List of completed tasks
            tasks: Optional list of pending tasks
            days: Number of days to include
            start_date: Start date for the range (default: today - days + 1)
        """
        if start_date is None:
            # Default behavior: last N days ending today
            today = date.today()
            start_date = today - timedelta(days=days - 1)

        stats_by_date: Dict[date, DailyStats] = {}

        # Initialize all days with zero values
        for i in range(days):
            d = start_date + timedelta(days=i)
            stats_by_date[d] = DailyStats(
                date=d,
                tracked_seconds=0,
                estimated_done_seconds=0,
                estimated_pending_seconds=0,
                tasks_completed=0,
            )

        # Aggregate time entries by date, splitting each entry across the calendar
        # days it actually spans (correct for past-dated and midnight-crossing rows).
        for entry in time_entries:
            start = entry.get("start_time")
            end = entry.get("end_time")
            if start and end:
                start_dt = datetime.fromisoformat(start) if isinstance(start, str) else start
                end_dt = datetime.fromisoformat(end) if isinstance(end, str) else end
                for day, secs in _split_seconds_by_day(start_dt, end_dt).items():
                    if day in stats_by_date:
                        stats_by_date[day].tracked_seconds += secs

        # Count completed tasks by their real completion day (completed_at, with a
        # due_date fallback for legacy rows) and aggregate estimated seconds.
        for task in done_tasks:
            if task.is_failed:
                continue
            day = _completion_day(task)
            if day and day in stats_by_date:
                stats_by_date[day].tasks_completed += 1
                stats_by_date[day].estimated_done_seconds += task.estimated_seconds

        # Add estimated seconds from pending tasks with due dates
        if tasks:
            for task in tasks:
                if task.due_date and task.due_date in stats_by_date:
                    stats_by_date[task.due_date].estimated_pending_seconds += task.estimated_seconds

        # Return sorted by date (oldest first for chart display)
        return sorted(stats_by_date.values(), key=lambda s: s.date)

    def calculate_project_stats(
        self,
        tasks: List[Task],
        done_tasks: List[Task],
        projects: List[Project],
    ) -> List[ProjectStats]:
        """Calculate stats grouped by project."""
        # Create lookup for project names
        project_names = {p.id: p.name for p in projects}
        project_names[None] = "Unassigned"

        # Group tasks by project
        stats_by_project: Dict[Optional[str], ProjectStats] = {}

        all_tasks = tasks + done_tasks
        for task in all_tasks:
            pid = task.project_id
            if pid not in stats_by_project:
                stats_by_project[pid] = ProjectStats(
                    project_id=pid,
                    project_name=project_names.get(pid, "Unknown"),
                    tracked_seconds=0,
                    tasks_completed=0,
                    tasks_pending=0,
                )

            stats_by_project[pid].tracked_seconds += task.spent_seconds

        # Count completed vs pending
        for task in done_tasks:
            if task.is_failed:
                continue
            pid = task.project_id
            if pid in stats_by_project:
                stats_by_project[pid].tasks_completed += 1

        for task in tasks:
            pid = task.project_id
            if pid in stats_by_project:
                stats_by_project[pid].tasks_pending += 1

        return list(stats_by_project.values())

    def filter_by_project(
        self,
        tasks: List[Task],
        done_tasks: List[Task],
        time_entries: List[Dict],
        project_id: Optional[str],
    ) -> tuple:
        """Filter tasks and time entries by project.

        Returns (filtered_tasks, filtered_done_tasks, filtered_entries).
        If project_id is None, returns all data unfiltered.
        """
        if project_id is None:
            return tasks, done_tasks, time_entries

        filtered_tasks = [t for t in tasks if t.project_id == project_id]
        filtered_done = [t for t in done_tasks if t.project_id == project_id]

        # Get task IDs for this project
        task_ids = {t.id for t in filtered_tasks + filtered_done if t.id is not None}
        filtered_entries = [e for e in time_entries if e.get("task_id") in task_ids]

        return filtered_tasks, filtered_done, filtered_entries

    def calculate_completion_streak(self, done_tasks: List[Task]) -> int:
        """Calculate the longest streak of consecutive days with completed tasks.

        Returns the number of consecutive days where at least one task was completed.
        Uses task due_date as a proxy for completion date.
        """
        done_tasks = [task for task in done_tasks if not task.is_failed]
        if not done_tasks:
            return 0

        # Collect all completion dates (completed_at, due_date fallback for legacy)
        completion_dates = set()
        for task in done_tasks:
            day = _completion_day(task)
            if day:
                completion_dates.add(day)

        if not completion_dates:
            return 0

        # Sort dates
        sorted_dates = sorted(completion_dates)

        # Find longest consecutive streak
        longest_streak = 1
        current_streak = 1

        for i in range(1, len(sorted_dates)):
            # Check if this date is consecutive to previous
            if (sorted_dates[i] - sorted_dates[i - 1]).days == 1:
                current_streak += 1
                longest_streak = max(longest_streak, current_streak)
            else:
                current_streak = 1

        return longest_streak

    def export_to_json(
        self,
        tasks: List[Task],
        done_tasks: List[Task],
        projects: List[Project],
        time_entries: List[Dict],
    ) -> str:
        """Export all stats data to JSON format."""
        # Calculate all stats
        overall = self.calculate_overall_stats(tasks, done_tasks, time_entries)
        project_stats = self.calculate_project_stats(tasks, done_tasks, projects)
        daily_stats = self.calculate_daily_stats(time_entries, done_tasks, tasks, days=30)
        streak = self.calculate_completion_streak(done_tasks)

        export_data: Dict[str, Any] = {
            "export_date": datetime.now().isoformat(),
            "overall_stats": {
                "tasks_completed": overall.total_tasks_completed,
                "tasks_pending": overall.total_tasks_pending,
                "total_time_tracked_seconds": overall.total_time_tracked_seconds,
                "avg_estimation_accuracy_percent": round(overall.avg_estimation_accuracy, 2),
                "tasks_with_estimates": overall.tasks_with_estimates,
                "longest_completion_streak_days": streak,
                "outcomes": asdict(overall.outcomes),
            },
            "projects": [
                {
                    "name": ps.project_name,
                    "tracked_seconds": ps.tracked_seconds,
                    "tasks_completed": ps.tasks_completed,
                    "tasks_pending": ps.tasks_pending,
                }
                for ps in project_stats
            ],
            "daily_stats": [
                {
                    "date": ds.date.isoformat(),
                    "tracked_seconds": ds.tracked_seconds,
                    "estimated_done_seconds": ds.estimated_done_seconds,
                    "estimated_pending_seconds": ds.estimated_pending_seconds,
                    "tasks_completed": ds.tasks_completed,
                }
                for ds in daily_stats
            ],
            "tasks": [
                {
                    "title": t.title,
                    "spent_seconds": t.spent_seconds,
                    "estimated_seconds": t.estimated_seconds,
                    "due_date": t.due_date.isoformat() if t.due_date else None,
                    "completed": False,
                }
                for t in tasks
            ]
            + [
                {
                    "title": t.title,
                    "spent_seconds": t.spent_seconds,
                    "estimated_seconds": t.estimated_seconds,
                    "due_date": t.due_date.isoformat() if t.due_date else None,
                    "completed_at": t.completed_at.isoformat() if t.completed_at else None,
                    "completed": not t.is_failed,
                    "failed": t.is_failed,
                }
                for t in done_tasks
            ],
        }

        return json.dumps(export_data, indent=2, ensure_ascii=False)



# Singleton instance
stats_service = StatsService()
