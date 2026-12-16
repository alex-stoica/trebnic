import asyncio
import pytest
from datetime import date, timedelta
from api import TrebnicAPI
from database import db
from services.remote_commands import RemoteCommands


@pytest.mark.parametrize("frequency,weekdays", [("days", []), ("weeks", [0, 2, 4]), ("months", [])])
async def test_remote_recurrence_round_trip(services, frequency, weekdays):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    task = await handler.api.add_task("Repeat")
    command = {"id": "recur", "name": "set_recurrence", "arguments": {
        "task_id": task.id, "frequency": frequency, "interval": 2,
        "weekdays": weekdays, "from_completion": True,
        "until": (date.today() + timedelta(days=365)).isoformat()}}
    result = await handler.execute(command)
    assert result["status"] == "applied"
    assert result["recurrence"]["frequency"] == frequency
    assert await handler.execute(command) == result
    for name, args in [("get_tasks", {}), ("get_project_tasks", {"project_id": None})]:
        read = await handler.dispatch(name, args)
        assert read["tasks"][0]["recurrence"] == result["recurrence"]
    await handler.dispatch("complete_task", {"task_id": task.id})
    next_task, = await handler.api.get_tasks()
    assert next_task.id != task.id and next_task.recurrent
    due = next_task.due_date
    cleared = await handler.dispatch("clear_recurrence", {"task_id": next_task.id})
    assert cleared["recurrence"] is None
    assert (await db.load_task_by_id(next_task.id))["due_date"] == due
    await handler.dispatch("complete_task", {"task_id": next_task.id})
    assert await handler.api.get_tasks() == []


@pytest.mark.parametrize("invalid", [
    {"frequency": "years"}, {"interval": True}, {"interval": 0}, {"interval": 1001},
    {"weekdays": [True]}, {"weekdays": [7]}, {"weekdays": [1, 1]},
    {"weekdays": "Monday"}, {"frequency": "days", "weekdays": [1]},
    {"from_completion": "false"}, {"until": "2026-02-30"}, {"until": "2000-01-01"},
])
async def test_invalid_recurrence_preserves_task(services, invalid):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    task = await handler.api.add_task("Repeat")
    before = await db.load_task_by_id(task.id)
    result = await handler.execute({"id": "bad-recur", "name": "set_recurrence",
        "arguments": {"task_id": task.id, "frequency": "weeks", **invalid}})
    assert result["status"] == "failed"
    assert await db.load_task_by_id(task.id) == before
    assert not task.recurrent


@pytest.mark.parametrize("name", ["set_recurrence", "clear_recurrence"])
async def test_recurrence_does_not_reopen_completed_task(services, name):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    task = await handler.api.add_task("Done")
    await handler.api.complete_task(task)
    result = await handler.execute({"id": "done-recur", "name": name,
        "arguments": {"task_id": task.id, "frequency": "days"}})
    assert result["status"] == "failed"
    assert (await db.load_task_by_id(task.id))["is_done"]


async def test_duplicate_delivery_creates_one_task(services):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    command = {"id": "duplicate-1", "name": "add_task", "arguments": {
        "title": "Buy milk", "due_date": "2026-11-09", "estimated_minutes": 5}}
    first, second = await asyncio.gather(handler.execute(command), handler.execute(command))
    assert first == second
    assert first["status"] == "applied"
    tasks = await handler.api.get_tasks()
    assert len(tasks) == 1
    assert tasks[0].estimated_seconds == 300
    assert tasks[0].due_date.isoformat() == "2026-11-09"
    restarted = RemoteCommands(TrebnicAPI(services), lambda: False)
    assert await restarted.execute(command) == first
    assert len(await restarted.api.get_tasks()) == 1


async def test_two_handlers_claim_one_command(services):
    api = TrebnicAPI(services)
    command = {"id": "redelivery", "name": "add_task", "arguments": {"title": "Once"}}
    left, right = (RemoteCommands(api, lambda: False) for _ in range(2))
    results = await asyncio.gather(left.execute(command), right.execute(command))
    assert len(await api.get_tasks()) == 1
    assert results[0] == results[1]
    assert results[0]["status"] == "applied"


async def test_locked_commands_wait_without_writes(services):
    handler = RemoteCommands(TrebnicAPI(services), lambda: True)
    command = {"id": "locked-1", "name": "add_task", "arguments": {"title": "Private"}}
    assert (await handler.execute(command))["status"] == "locked"
    assert await handler.api.get_tasks() == []
    assert await db.get_setting("remote_command:locked-1", None) is None
    handler.is_locked = lambda: False
    assert (await handler.execute(command))["status"] == "applied"


@pytest.mark.parametrize("arguments", [
    {"title": ""}, {"title": "Milk", "estimated_minutes": -1},
    {"title": "Milk", "estimated_minutes": True},
    {"title": "Milk", "due_date": "2026-02-30"},
])
async def test_invalid_commands_do_not_modify_tasks(services, arguments):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    result = await handler.execute({"id": "invalid-1", "name": "add_task", "arguments": arguments})
    assert result["status"] == "failed"
    assert await handler.api.get_tasks() == []


async def test_interrupted_execution_is_not_repeated(services):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    await db.set_setting("remote_command:interrupted", '{"status":"uncertain"}')
    result = await handler.execute({"id": "interrupted", "name": "add_task", "arguments": {"title": "Milk"}})
    assert result["status"] == "uncertain"
    assert await handler.api.get_tasks() == []


async def test_mutations_and_readback(services):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    task = await handler.api.add_task("Test")
    result = await handler.execute({"id":"date", "name":"set_due_date", "arguments":{"task_id":task.id,"due_date":"2026-11-10"}})
    assert result["status"] == "applied"
    read = await handler.execute({"id":"read", "name":"get_tasks"})
    assert read["tasks"][0]["due_date"] == "2026-11-10"
    await handler.execute({"id":"done", "name":"complete_task", "arguments":{"task_id":task.id}})
    assert await handler.api.get_tasks() == []
    await handler.execute({"id":"delete", "name":"delete_task", "arguments":{"task_id":task.id}})
    assert await db.load_task_by_id(task.id) is None


@pytest.mark.parametrize("duration,unit,seconds", [(25,"minutes",1500),(1.5,"hours",5400)])
async def test_log_time_is_persisted_once(services, duration, unit, seconds):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    task = await handler.api.add_task("Reading")
    command = {"id":"time-1", "name":"log_time", "arguments":{
        "task_id":task.id,"duration":duration,"unit":unit}}
    result = await handler.execute(command)
    assert result["status"] == "applied"
    assert result["logged_seconds"] == seconds
    restarted = RemoteCommands(TrebnicAPI(services), lambda: False)
    assert await restarted.execute(command) == result
    row = await db.load_task_by_id(task.id)
    assert row["spent_seconds"] == seconds
    assert not row["is_done"]


@pytest.mark.parametrize("duration,unit", [(True,"hours"),(-1,"minutes"),(float("nan"),"hours"),(200,"hours"),(1,"days"),(1e308,"hours")])
async def test_invalid_logged_time_is_rejected(services, duration, unit):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    task = await handler.api.add_task("Reading")
    result = await handler.execute({"id":"bad-time","name":"log_time","arguments":{
        "task_id":task.id,"duration":duration,"unit":unit}})
    assert result["status"] == "failed"
    assert (await db.load_task_by_id(task.id))["spent_seconds"] == 0


async def test_notes_append_once_and_preserve_task_data(services):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    task = await handler.api.add_task("Reading", estimated_seconds=3600)
    await handler.api.add_task_note(task, "Existing note")
    command = {"id": "note-1", "name": "add_task_note", "arguments": {
        "task_id": task.id, "note": "  Reviewed chapter one  "}}
    first = await handler.execute(command)
    assert first["status"] == "applied"
    restarted = RemoteCommands(TrebnicAPI(services), lambda: False)
    assert await restarted.execute(command) == first
    row = await db.load_task_by_id(task.id)
    assert row["notes"] == "Existing note\n\nReviewed chapter one"
    assert row["estimated_seconds"] == 3600
    assert row["spent_seconds"] == 0
    assert not row["is_done"]


@pytest.mark.parametrize("note", [None, 7, "", "   ", "x" * 4001])
async def test_invalid_notes_do_not_change_task(services, note):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    task = await handler.api.add_task("Reading")
    result = await handler.execute({"id": "bad-note", "name": "add_task_note",
                                    "arguments": {"task_id": task.id, "note": note}})
    assert result["status"] == "failed"
    assert (await db.load_task_by_id(task.id))["notes"] == ""


async def test_project_queries_filter_status_paginate_and_exclude_drafts(services):
    from datetime import date
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    project = await handler.api.create_project("Research")
    other = await handler.api.create_project("Other")
    first = await handler.api.add_task("Pending", project_id=project.id, due_date=date(2026, 11, 10))
    draft = await handler.api.add_task("Draft", project_id=project.id)
    draft.is_draft = True
    await services.task.persist_task(draft)
    done = await handler.api.add_task("Finished", project_id=project.id)
    await handler.api.complete_task(done)
    await handler.api.add_task("Elsewhere", project_id=other.id)
    unassigned = await handler.api.add_task("Unassigned")
    projects = await handler.dispatch("get_projects", {})
    assert {"id": project.id, "name": "Research", "icon": project.icon, "color": project.color} in projects["projects"]
    args = {"project_id": project.id, "status": "all", "limit": 1}
    page = await handler.dispatch("get_project_tasks", args)
    assert page["total"] == 2 and page["next_offset"] == 1
    second = await handler.dispatch("get_project_tasks", dict(args, offset=1))
    assert second["next_offset"] is None
    assert {page["tasks"][0]["id"], second["tasks"][0]["id"]} == {first.id, done.id}
    for status, expected in [("pending", first), ("completed", done)]:
        result = await handler.dispatch("get_project_tasks", {"project_id": project.id, "status": status})
        assert [row["id"] for row in result["tasks"]] == [expected.id]
    result = await handler.dispatch("get_project_tasks", {"project_id": None})
    assert [row["id"] for row in result["tasks"]] == [unassigned.id]
    result = await handler.execute({"id": "dated-project", "name": "get_project_tasks",
                                    "arguments": {"project_id": project.id, "status": "pending"}})
    assert result["tasks"][0]["due_date"] == "2026-11-10"


@pytest.mark.parametrize("args", [{"project_id": "missing"}, {"project_id": 4},
    {"offset": -1}, {"limit": True}, {"limit": 101}, {"status": "unknown"}])
async def test_project_queries_reject_invalid_filters(services, args):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    result = await handler.execute({"id": "bad-project", "name": "get_project_tasks", "arguments": args})
    assert result["status"] == "failed"


async def test_remote_reads_stay_out_of_settings(services):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    for i in range(12):
        result = await handler.execute({"id": str(i), "name": "get_tasks"})
        assert result["status"] == "applied"
    async with db._get_connection() as conn:
        assert not await conn.execute_fetchall("SELECT key FROM settings WHERE key GLOB 'remote_command:*'")


async def test_receipt_expiry_preserves_legacy_replays_and_settings(services):
    await db.set_setting("remote_command:old", '{"status":"applied"}')
    await db.set_setting("remote_command:legacy", '{"status":"uncertain"}')
    await db.set_setting("keep", True)
    async with db._transaction() as conn:
        await conn.execute("UPDATE settings SET receipt_at=1 WHERE key IN ('remote_command:old','keep')")
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    command = {"id": "new", "name": "add_task", "arguments": {"title": "New"}}
    created = await handler.execute(command)
    assert await handler.execute(command) == created
    assert (await handler.execute(dict(command, id="legacy")))["status"] == "uncertain"
    assert await db.get_setting("remote_command:old") is None
    assert await db.get_setting("keep") is True
    async with db._get_connection() as conn:
        rows = await conn.execute_fetchall("SELECT receipt_at FROM settings WHERE key GLOB 'remote_command:*'")
        assert len(rows) == 2 and all(r[0] > 1 for r in rows)


async def test_remote_assignment_and_fractional_minutes(services):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    project = await handler.api.create_project("Work")
    result = await handler.execute({"id": "create", "name": "add_task",
                                     "arguments": {"title": "Ticket", "project_id": project.id}})
    assert result["project_id"] == project.id
    item = {"task_id": result["task_id"]}
    for index, project_id in enumerate((None, project.id)):
        changed = await handler.execute({"id": f"move{index}", "name": "assign_project",
                                         "arguments": {**item, "project_id": project_id}})
        assert changed["status"] == "applied"
        assert (await db.load_task_by_id(item["task_id"]))["project_id"] == project_id
    logged = await handler.execute({"id": "half", "name": "log_time",
                                    "arguments": {**item, "duration": 0.5, "unit": "minutes"}})
    assert logged["total_spent_minutes"] == logged["logged_minutes"] == 0.5
    entries = await handler.dispatch("get_time_entries", item)
    entry, = entries["entries"]
    assert entry["duration_seconds"] == entries["total_seconds"] == 30
    assert entry["duration_minutes"] == entries["total_minutes"] == 0.5
    stats = await handler.dispatch("get_stats", {})
    assert stats["overall"]["total_time_tracked_minutes"] == 0.5


@pytest.mark.parametrize("name", ["add_task", "log_time", "complete_task", "delete_task", "add_task_note", "create_project"])
async def test_receipt_failure_rolls_back_before_redelivery(services, name):
    from database import DatabaseError
    from events import event_bus, AppEvent

    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    task = await handler.api.add_task("Keep")
    args = {"add_task": {"title": "New"}, "create_project": {"name": "Work"},
            "log_time": {"task_id": task.id, "duration_minutes": 1},
            "complete_task": {"task_id": task.id, "duration_minutes": 1},
            "add_task_note": {"task_id": task.id, "note": "Unique"}}
    command = {"id": "atomic", "name": name, "arguments": args.get(name, {"task_id": task.id})}
    before = len(services.state.projects)
    changes = []
    for event in (AppEvent.TASK_CREATED, AppEvent.TASK_COMPLETED, AppEvent.TASK_DELETED, AppEvent.REFRESH_UI):
        event_bus.subscribe(event, changes.append)
    async with db._get_connection() as conn:
        await conn.execute("""CREATE TEMP TRIGGER fail_receipt BEFORE INSERT ON settings
            WHEN NEW.key='remote_command:atomic' BEGIN SELECT RAISE(ABORT,'storage busy'); END""")
    with pytest.raises(DatabaseError):
        await handler.execute(command)
    assert not changes and await db.remote_receipt("remote_command:atomic") is None
    assert services.state.tasks == [task] and not services.state.done_tasks
    assert not task.notes and not task.spent_seconds and len(services.state.projects) == before
    row, = await db.load_tasks()
    assert row["id"] == task.id and not row["is_done"] and not row["notes"]
    assert not await db.load_time_entries()
    async with db._get_connection() as conn:
        await conn.execute("DROP TRIGGER fail_receipt")
    result = await handler.execute(command)
    assert result["status"] == "applied"
    assert await RemoteCommands(handler.api, lambda: False).execute(command) == result
    assert len(await db.load_time_entries()) == int(name in ("log_time", "complete_task"))
    assert len(await db.load_tasks()) == 1 + (name == "add_task") - (name == "delete_task")


async def test_cancelled_receipt_isolated_from_other_tasks(services, monkeypatch):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    entered = asyncio.Event()

    async def stalled(*args, **kwargs):
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(db, "set_setting", stalled)
    command = {"id": "cancel", "name": "add_task", "arguments": {"title": "Pending"}}
    writer = asyncio.create_task(handler.execute(command))
    await asyncio.wait_for(entered.wait(), 2)
    reader = asyncio.create_task(db.load_tasks())
    await asyncio.sleep(0)
    assert not reader.done()
    writer.cancel()
    with pytest.raises(asyncio.CancelledError):
        await writer
    assert not await asyncio.wait_for(reader, 2)
    assert not services.state.tasks and not await db.remote_receipt("remote_command:cancel")


@pytest.mark.parametrize("done", [False, True])
async def test_project_and_inclusive_date_filters(services, done):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    project = await handler.api.create_project("Folder")
    day = date.today()
    for title, pid, due in [("A", project.id, day), ("B", None, day - timedelta(days=1)),
                            ("C", None, day), ("D", None, day + timedelta(days=1))]:
        task = await handler.api.add_task(title, project_id=pid, due_date=due)
        if done:
            await handler.api.complete_task(task)
    name = "get_done_tasks" if done else "get_tasks"
    args = {"due_after": day.isoformat(), "due_before": day.isoformat()}
    for filters, expected in [({}, {"A", "C"}), ({"project_id": None, "limit": 1}, {"C"}),
                              ({"project_id": project.id}, {"A"})]:
        result = await handler.dispatch(name, {**args, **filters})
        assert {item["title"] for item in result["tasks"]} == expected


async def test_time_entry_pages_keep_totals_and_order(services):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    task = await handler.api.add_task("Archive")
    async with db._transaction() as conn:
        await conn.executemany("INSERT INTO time_entries(task_id,start_time,end_time) VALUES(?,?,?)",
                               [(task.id, "2024-01-01T10:00:00", "2024-01-01T10:00:30")] * 1000)
    args = {"task_id": task.id}
    ids = []
    for offset in range(0, 1000, 100):
        page = await handler.dispatch("get_time_entries", args)
        assert page["count"] == 1000 and page["total_seconds"] == 30000 and page["total_minutes"] == 500
        assert len(page["entries"]) == 100
        ids.extend(e["id"] for e in page["entries"])
        assert page["next_offset"] == (offset + 100 if offset < 900 else None)
        args["offset"] = page["next_offset"]
    assert ids == sorted(set(ids), reverse=True) and len(ids) == 1000


@pytest.mark.parametrize("name", ["log_time", "complete_task"])
@pytest.mark.parametrize("when", [{"days_ago": 10**30}, {"days_ago": date.today().toordinal()},
                                  {"ended_at": "0001-01-01T00:00:00"}])
async def test_invalid_date_does_not_interrupt_commands(services, name, when):
    handler = RemoteCommands(TrebnicAPI(services), lambda: False)
    task = await handler.api.add_task("Bounds")
    args = {"task_id": task.id, "duration_minutes": 5, **when}
    result = await handler.execute({"name": name, "id": "bad", "arguments": args})
    assert result["status"] == "failed"
    assert not await db.load_time_entries() and not task.completed_at
    assert (await handler.execute({"name": "get_tasks", "id": "next"}))["count"] == 1
