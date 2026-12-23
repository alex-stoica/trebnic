import asyncio
from datetime import date, datetime

import pytest

from api import TrebnicAPI
from config import RecurrenceFrequency
from database import db, DatabaseError
from models.entities import Task
from registry import registry, Services


async def test_creation_date_survives_edits_restore_and_is_fresh_for_new_occurrences(services):
    api = TrebnicAPI(services)
    before = datetime.now()
    task = await api.add_task("Exercise", project_id="sport", due_date=date.today())
    draft = await api.add_draft("Draft")
    assert before <= task.created_at <= draft.created_at <= datetime.now()
    await api.set_recurrence(task, RecurrenceFrequency.DAYS)
    backup = await db.export_all()
    old_date = "2024-01-02T03:04:05"
    for row in backup["tasks"]:
        if row["id"] == task.id:
            row["created_at"] = old_date
        else:
            row.pop("created_at")  # Backups made before creation dates were recorded.
    await db.import_all(**{k: backup[k] for k in ("projects", "tasks", "time_entries", "daily_notes", "settings")})
    row = await db.load_task_by_id(task.id)
    task = Task.from_dict(row)
    assert task.created_at == datetime.fromisoformat(old_date)
    await services.task.set_task_estimate(task, 300)
    successor = await api.complete_task(task)
    copy = await services.task.duplicate_task(task)
    assert task.created_at == datetime.fromisoformat(old_date)
    assert before <= successor.created_at <= copy.created_at <= datetime.now()
    assert successor.project_id == "sport"
    assert (await db.load_task_by_id(draft.id))["created_at"] is None
    exported = {row["id"]: row for row in (await api.export_data())["tasks"]}
    assert exported[task.id]["created_at"] == old_date
    assert exported[copy.id]["created_at"] == copy.created_at.isoformat()


@pytest.mark.parametrize("other_project", ["personal", "work"])
async def test_homonymous_series_keep_their_own_successors_and_history(services, other_project):
    api = TrebnicAPI(services)
    first = await api.add_task("Review", project_id="personal")
    other = await api.add_task("Review", project_id=other_project)
    for task in (first, other):
        await api.set_recurrence(task, RecurrenceFrequency.DAYS)
        await api.log_time(task, 120)
    assert first.series_id and other.series_id and first.series_id != other.series_id

    next_first = await api.complete_task(first)
    next_other = await api.complete_task(other)
    assert next_first.series_id == first.series_id
    assert next_other.series_id == other.series_id
    assert next_first.due_date == next_other.due_date
    await services.task.rename_task(next_first, "Monthly review")
    await services.task.assign_project(next_first, "sport")

    assert await services.task.delete_all_recurring_tasks(next_first) == 2
    assert {r["id"] for r in await db.load_tasks()} == {other.id, next_other.id}
    assert not await db.load_time_entries_for_task(first.id)
    assert len(await db.load_time_entries_for_task(other.id)) == 1


async def test_copy_and_reenable_start_independent_series(services):
    api = TrebnicAPI(services)
    original = await api.add_task("Review")
    await api.set_recurrence(original, RecurrenceFrequency.WEEKS)
    successor = await api.complete_task(original)
    copy = await services.task.duplicate_task(successor)
    assert copy.series_id and copy.series_id != successor.series_id

    await api.clear_recurrence(successor)
    assert successor.series_id is None
    await api.set_recurrence(successor, RecurrenceFrequency.DAYS)
    assert successor.series_id and successor.series_id != original.series_id
    await api.set_recurrence(successor, RecurrenceFrequency.WEEKS)
    assert await services.task.delete_all_recurring_tasks(original) == 1
    assert {r["id"] for r in await db.load_tasks()} == {copy.id, successor.id}


async def test_series_deletion_matches_timer_tasks_by_stored_membership(services, monkeypatch):
    api = TrebnicAPI(services)
    one = await api.add_task("Review")
    two = await api.add_task("Review")
    old_timer_copy = Task.from_dict(await db.load_task_by_id(one.id))
    for task in (one, two):
        await api.set_recurrence(task, RecurrenceFrequency.DAYS)
    next_one = await api.complete_task(one)
    matched = []

    async def finish_matching(predicate):
        matched.extend(task.id for task in (old_timer_copy, two) if predicate(task))

    monkeypatch.setattr(registry.get(Services.TIMER), "finish_matching", finish_matching)
    assert await services.task.delete_all_recurring_tasks(next_one) == 2
    assert matched == [one.id]


async def test_concurrent_and_retried_completion_creates_one_successor(services):
    api = TrebnicAPI(services)
    task = await api.add_task("Review")
    await api.set_recurrence(task, RecurrenceFrequency.DAYS)
    another_view = Task.from_dict(await db.load_task_by_id(task.id))
    results = await asyncio.gather(
        services.task.complete_task(task), services.task.complete_task(another_view)
    )
    child, = [value for value in results if value is not None]
    assert child.series_id == task.series_id
    assert await services.task.uncomplete_task(task)
    assert [r["id"] for r in await db.load_tasks()] == [task.id]
    child = await services.task.complete_task(task)
    await services.task.rename_task(child, "Renamed")
    assert not await services.task.uncomplete_task(task)
    assert (await db.load_task_by_id(child.id))["title"] == "Renamed"
    assert len(await db.load_tasks()) == 2


async def test_successor_failure_rolls_back_completion(services, monkeypatch):
    api = TrebnicAPI(services)
    task = await api.add_task("Review")
    await api.set_recurrence(task, RecurrenceFrequency.DAYS)
    original_save = db._save_task

    async def fail_on_insert(conn, data, previous):
        if previous is None:
            raise DatabaseError("Simulated write failure")
        return await original_save(conn, data, previous)

    with monkeypatch.context() as patch:
        patch.setattr(db, "_save_task", fail_on_insert)
        with pytest.raises(DatabaseError):
            await services.task.complete_task(task)
    assert not (await db.load_task_by_id(task.id))["is_done"]
    assert task.completed_at is None
    assert (await services.task.complete_task(task)).series_id == task.series_id


async def test_series_round_trip_and_legacy_backup(services):
    api = TrebnicAPI(services)
    root = await api.add_task("Review")
    await api.set_recurrence(root, RecurrenceFrequency.DAYS)
    child = await api.complete_task(root)
    for snapshot in (await api.export_data(), await db.export_all()):
        assert {task["series_id"] for task in snapshot["tasks"]} == {root.series_id}
        await api.import_data(snapshot)
        assert (await db.load_task_by_id(child.id))["series_id"] == root.series_id

    for task in snapshot["tasks"]:
        del task["series_id"]
    await api.import_data(snapshot)
    restored = [Task.from_dict(row) for row in await db.load_tasks()]
    assert len(restored) == len({task.series_id for task in restored}) == 2
    assert all(task.series_id for task in restored)
    assert await services.task.delete_all_recurring_tasks(restored[1]) == 1
    assert (await db.load_task_by_id(root.id))["is_done"]


@pytest.mark.parametrize(("year", "day", "february"), [(2027, 28, 28), (2027, 30, 28), (2027, 31, 28), (2028, 31, 29)])
async def test_monthly_rule_survives_short_month_and_restore(services, year, day, february):
    api = TrebnicAPI(services)
    january = await api.add_task("Monthly", due_date=date(year, 1, day))
    await api.set_recurrence(january, RecurrenceFrequency.MONTHS)
    assert january.due_date == date(year, 1, day)
    short_month = await api.complete_task(january)
    assert short_month.due_date == date(year, 2, february)
    await db.delete_task(january.id)
    for snapshot in (await api.export_data(), await db.export_all()):
        await api.import_data(snapshot)
        task = Task.from_dict(await db.load_task_by_id(short_month.id))
        assert (await api.complete_task(task)).due_date == date(year, 3, day)


@pytest.mark.parametrize("upgrade", [True, False])
async def test_monthly_day_recovered_from_legacy_history(services, upgrade):
    api = TrebnicAPI(services)
    root = await api.add_task("Monthly", due_date=date(2027, 1, 31))
    await api.set_recurrence(root, RecurrenceFrequency.MONTHS)
    february = await api.complete_task(root)
    march = await api.complete_task(february)
    await api.set_due_date(march, date(2027, 3, 28))
    if upgrade:
        async with db._transaction() as conn:
            await conn.execute("ALTER TABLE tasks DROP COLUMN recurrence_month_day")
        db._initialized = False
        await db.init_db()
    else:
        snapshot = await db.export_all()
        for task in snapshot["tasks"]:
            del task["recurrence_month_day"]
        await api.import_data(snapshot)
    restored = Task.from_dict(await db.load_task_by_id(march.id))
    assert restored.due_date == date(2027, 3, 28)
    assert (await api.complete_task(restored)).due_date == date(2027, 4, 30)


async def test_monthly_date_edit_and_end_date(services):
    api = TrebnicAPI(services)
    root = await api.add_task("Monthly", due_date=date(2027, 1, 31))
    with pytest.raises(ValueError, match="first occurrence"):
        await api.set_recurrence(root, RecurrenceFrequency.MONTHS, until=date(2027, 1, 30))
    assert not (await db.load_task_by_id(root.id))["recurrent"]
    await api.set_recurrence(root, RecurrenceFrequency.MONTHS, until=date(2027, 3, 30))
    february = await api.complete_task(root)
    assert await api.complete_task(february) is None
    await services.task.uncomplete_task(february)
    await api.set_due_date(february, date(2027, 2, 20))
    assert (await api.complete_task(february)).due_date == date(2027, 3, 20)


async def test_monthly_first_clamp_and_completion_based_schedule(services, monkeypatch):
    class FirstOfFebruary(date):
        @classmethod
        def today(cls):
            return cls(2025, 2, 1)

    monkeypatch.setattr("services.recurrence.date", FirstOfFebruary)
    api = TrebnicAPI(services)
    task = await api.add_task("Monthly")
    await api.set_recurrence(task, RecurrenceFrequency.MONTHS)
    assert task.due_date == date(2025, 2, 28)
    assert (await api.complete_task(task)).due_date == date(2025, 3, 31)
    moving = await api.add_task("Monthly")
    await api.set_recurrence(moving, RecurrenceFrequency.MONTHS, from_completion=True)
    child = await api.complete_task(moving, ended_at=datetime(2025, 1, 31))
    assert child.due_date == date(2025, 2, 28)
    assert (await api.complete_task(child, ended_at=datetime(2025, 2, 20))).due_date == date(2025, 3, 20)


async def test_updating_the_estimate_carries_into_each_new_occurrence(services):
    api = TrebnicAPI(services)
    task = await api.add_task("Planul zilei")
    await api.set_recurrence(task, RecurrenceFrequency.DAYS)
    await services.task.set_task_estimate(task, 600)
    for _ in range(2):
        task = await api.complete_task(task)
        assert (await db.load_task_by_id(task.id))["estimated_seconds"] == 600
