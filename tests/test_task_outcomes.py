from datetime import date, datetime

import pytest

from models.entities import Task
from services.stats import stats_service


def test_task_outcomes_use_original_estimates_and_count_late_completions():
    due = date(2026, 12, 1)
    closed = [
        Task("Late", 5400, 9000, None, due, id=1, initial_estimated_seconds=3600, completed_at=datetime(2026, 12, 4)),
        Task("Early", 1800, 7200, None, due, id=2, completed_at=datetime(2026, 11, 30)),
        Task("Exact", 60, 60, None, due, id=3, completed_at=datetime(2026, 12, 1)),
        Task("Unknown time", 0, 0, None, due, id=4),
        Task("Failed", 0, 10800, None, due, id=5, is_failed=True, completed_at=datetime(2026, 12, 10)),
        Task("Logged failure", 1200, 60, None, None, id=6, is_failed=True),
    ]
    stats = stats_service.calculate_overall_stats([Task("Pending", 0, 0, None, due)], closed, []).outcomes
    assert stats.success_percent == pytest.approx(100 * 4 / 6)
    assert (stats.average_delay_days, stats.dated_completions) == (1, 3)
    assert (stats.comparable_estimates, stats.exact_estimates) == (3, 1)
    assert (stats.underestimated.mean_seconds, stats.underestimated.mean_percent) == (1800, 50)
    assert (stats.overestimated.mean_seconds, stats.overestimated.mean_percent) == (5400, 75)
    assert stats.largest_completed_estimate.task_id == 2 and stats.most_work_completed.task_id == 1
    assert stats.largest_failed_estimate.task_id == 5 and stats.most_work_failed.task_id == 6


def test_empty_stats_and_failures_without_time():
    for tasks, rate in [([], None), ([Task("Failed", 0, 0, None, None, is_failed=True)], 0)]:
        stats = stats_service.calculate_overall_stats([], tasks, []).outcomes
        assert stats.success_percent == rate
        assert stats.average_delay_days is None and stats.comparable_estimates == 0
        assert stats.largest_failed_estimate is None and stats.most_work_failed is None
