import calendar
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Optional, List

from config import RecurrenceFrequency
from models.entities import Task


@dataclass(frozen=True)
class RecurrenceRule:
    frequency: RecurrenceFrequency
    interval: int = 1
    weekdays: tuple[int, ...] = ()
    from_completion: bool = False
    until: Optional[date] = None

    def apply(self, task: Task) -> Task:
        if self.weekdays and self.frequency != RecurrenceFrequency.WEEKS:
            raise ValueError("Weekdays require weekly recurrence")
        if self.until and self.until < date.today():
            raise ValueError("Recurrence end date cannot be in the past")
        result = replace(task, recurrent=True, recurrence_frequency=self.frequency,
                         recurrence_interval=self.interval, recurrence_weekdays=sorted(self.weekdays),
                         recurrence_from_completion=self.from_completion, recurrence_end_date=self.until,
                         recurrence_end_type="on_date" if self.until else "never")
        set_initial_recurrence_date(result)
        if self.until and (result.due_date is None or result.due_date > self.until):
            raise ValueError("Recurrence ends before the first occurrence")
        return result


def _add_months(base: date, months: int, month_day: Optional[int]) -> date:
    """Advance months, clamping the scheduled day."""
    total_months = base.year * 12 + base.month - 1 + months
    new_year = total_months // 12
    new_month = total_months % 12 + 1
    last_day_of_month = calendar.monthrange(new_year, new_month)[1]
    clamped_day = min(month_day or base.day, last_day_of_month)
    return date(new_year, new_month, clamped_day)


def _find_next_weekday(base: date, weekdays: List[int], interval: int = 1) -> Optional[date]:
    if not weekdays:
        return None

    sorted_days = sorted(weekdays)
    base_weekday = base.weekday()

    # Check for a later weekday in the same week (still within this cycle)
    for wd in sorted_days:
        if wd > base_weekday:
            return base + timedelta(days=(wd - base_weekday))

    # Past the last weekday this week — jump `interval` weeks, return first weekday
    cycle_monday = base - timedelta(days=base_weekday) + timedelta(weeks=interval)
    return cycle_monday + timedelta(days=sorted_days[0])


def _calculate_by_frequency(
    base: date,
    frequency: RecurrenceFrequency,
    interval: int,
    weekdays: List[int],
    month_day: Optional[int] = None,
) -> date:
    """Calculate next date based on recurrence frequency.
    """
    if frequency == RecurrenceFrequency.DAYS:
        return base + timedelta(days=interval)
    
    if frequency == RecurrenceFrequency.WEEKS:
        next_weekday = _find_next_weekday(base, weekdays, interval)
        if next_weekday:
            return next_weekday
        return base + timedelta(weeks=interval)
    
    if frequency == RecurrenceFrequency.MONTHS:
        return _add_months(base, interval, month_day)
    
    # Fallback for unknown frequency
    return base + timedelta(weeks=1)


def _has_recurrence_ended(next_date: date, task: Task) -> bool:
    if task.recurrence_end_type != "on_date":
        return False
    if task.recurrence_end_date is None:
        return False
    return next_date > task.recurrence_end_date


def calculate_next_recurrence(task: Task, as_of: Optional[date] = None) -> Optional[date]:
    if not task.recurrent:
        return None
    if not task.due_date:
        return None

    base = task.due_date
    today = as_of or date.today()
    interval = max(1, task.recurrence_interval)
    if task.recurrence_frequency == RecurrenceFrequency.DAYS and base < today:
        base += timedelta(days=(today - base).days // interval * interval)
    while True:
        next_date = _calculate_by_frequency(
            base, task.recurrence_frequency, interval,
            task.recurrence_weekdays, task.recurrence_month_day,
        )
        if next_date > today:
            break
        base = next_date

    if _has_recurrence_ended(next_date, task):
        return None

    return next_date


def set_initial_recurrence_date(task: Task) -> None:
    if task.due_date is not None:
        return
    base = date.today() - timedelta(days=1)
    if task.recurrence_frequency == RecurrenceFrequency.MONTHS and not task.recurrence_from_completion:
        task.recurrence_month_day = base.day
    next_date = calculate_next_recurrence_from_date(task, base)
    if next_date:
        task.due_date = next_date


def calculate_next_recurrence_from_date(task: Task, base_date: date) -> Optional[date]:
    """Calculate the next recurrence date from a specific base date.

    Used for "recur from completion" mode where the next occurrence
    is calculated from the completion date rather than the original due date.
    """
    if not task.recurrent:
        return None

    next_date = _calculate_by_frequency(
        base=base_date,
        frequency=task.recurrence_frequency,
        interval=task.recurrence_interval,
        weekdays=task.recurrence_weekdays,
    )

    if _has_recurrence_ended(next_date, task):
        return None

    return next_date
