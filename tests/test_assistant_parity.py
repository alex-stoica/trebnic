import json
from datetime import date, timedelta
from unittest.mock import Mock

import pytest

from api import TrebnicAPI
from database import db
from models.entities import AppState, Project, Task
from services.assistant_catalog import TOOLS
from services.claude_service import ClaudeService
from services.daily_notes_service import DailyNoteService
from services.remote_commands import RemoteCommands
from ui.components.project_sidebar_item import ProjectSidebarItem
from ui.components.task_tile import TaskTile


@pytest.mark.parametrize("channel", ["claude", "bridge"])
async def test_whole_catalog_on_both_channels(services, channel):
    api = TrebnicAPI(services)
    services.daily_notes = DailyNoteService()
    bridge, claude = RemoteCommands(api, lambda: False), ClaudeService(api)
    used = []

    async def call(name, /, **args):
        used.append(name)
        if channel == "claude":
            raw, _ = await claude._execute_tool(name, args, services.state)
            result = json.loads(raw)
            assert "error" not in result, result
            return result
        result = await bridge.execute({"id": str(len(used)), "name": name, "arguments": args})
        assert result["status"] == "applied", result
        return result

    project = await call("create_project", name="Sample project", color="#FFE082")
    assert project["id"] in {p["id"] for p in (await call("get_projects"))["projects"]}
    due = (date.today() + timedelta(days=1)).isoformat()
    task = await call("add_task", title="Example", due_date=due, estimated_minutes=5,
                      project_id=project["id"], frequency="days")
    assert task["due_date"] == due and task["estimated_minutes"] == 5 and task["recurrence"]["frequency"] == "days"
    item = {"task_id": task["id"]}
    assert task["project_id"] == project["id"]
    await call("rename_task", **item, new_title="Updated")
    await call("assign_project", **item, project_id=None)
    assert (await call("get_project_tasks", project_id=None))["tasks"][0]["title"] == "Updated"
    await call("set_due_date", **item, due_date=due)
    postponed = (await call("postpone_task", **item))["new_due_date"]
    await call("add_task_note", **item, note="Note")
    await call("set_recurrence", **item, frequency="days", until=postponed)
    assert (await call("get_tasks"))["tasks"][0]["recurrence"]["until"] == postponed
    await call("clear_recurrence", **item)
    await call("log_time", **item, duration=0.25, unit="hours", days_ago=1)
    assert (await call("get_time_entries", **item))["total_minutes"] == 15
    await call("complete_task", **item, duration_minutes=5, days_ago=1)
    assert (await call("get_done_tasks"))["tasks"][0]["spent_minutes"] == 20
    await call("save_daily_note", date=due, content="Daily note")
    assert (await call("get_recent_notes"))["notes"][0]["content"] == "Daily note"
    draft = await call("add_draft", title="Draft", project_id=project["id"])
    assert (await call("get_drafts"))["drafts"][0]["id"] == draft["id"]
    await call("publish_draft", task_id=draft["id"])
    assert "overall" in await call("get_stats")
    await call("delete_task", **item)
    assert set(used) == {tool["name"] for tool in TOOLS}


@pytest.mark.parametrize("color", ["#FFF4C0", "#102023"])
def test_project_accent_on_navigation_and_task(color):
    from config import COLORS
    project = Project("p", "Atelier de ceramică", "P", color)
    row = ProjectSidebarItem(project, Mock(), Mock())
    segment = row.with_color_rail()
    assert segment.content is row and segment.border.left.width == 4 and segment.border.left.color == color
    row.set_selected(True)
    assert row.title.controls[0].value == project.icon and segment.border.left.color == color
    task = Task("Read", 0, 300, project.id, None)
    for done in (True, False):
        tile = TaskTile(task, done, AppState(is_mobile=True), project).build()
        tag = tile.content.controls[1].controls[1]
        assert tag.content.value == project.name and tag.content.color != color
        assert tag.bgcolor == COLORS["input_bg"] and tag.border.left.color == color


@pytest.mark.parametrize("done", [True, False])
def test_task_places_date_before_project_on_both_layouts(done):
    project = Project("p", "Project", "P", "#323456")
    task = Task("Task", 300, 600, "p", date.today() + timedelta(days=1))
    for mobile in (True, False):
        tile = TaskTile(task, done, AppState(is_mobile=mobile, projects=[project]), project)
        tags = tile.build().content.controls[1]
        assert tags.controls[0].content.value == tile.display.due_date_display
        assert tags.controls[1].content.value == project.name


async def test_atomic_monthly_creation_and_retry(services):
    api = TrebnicAPI(services)
    remote = RemoteCommands(api, lambda: False)
    year = date.today().year + 1
    first = date(year, 1, 31)
    args = {"title": "Rent", "estimated_minutes": 15, "project_id": "personal",
            "frequency": "months", "due_date": first.isoformat()}
    for index, invalid in enumerate([{"weekdays": [0]}, {"until": first.replace(day=30).isoformat()},
                                     {"frequency": None}, {"project_id": "missing"}]):
        assert (await remote.execute({"id": f"bad{index}", "name": "add_task", "arguments": args | invalid}))["status"] == "failed"
    assert not await db.load_tasks()
    command = {"id": "monthly", "name": "add_task", "arguments": args}
    result = await remote.execute(command)
    assert result["status"] == "applied" and await remote.execute(command) == result
    row, = await db.load_tasks()
    task = Task.from_dict(row)
    assert task.series_id and task.due_date == first and task.recurrence_month_day == 31
    assert task.estimated_seconds == 900 and task.project_id == "personal"
    february = await api.complete_task(task)
    assert february.due_date.month == 2
    assert (await api.complete_task(february)).due_date == date(year, 3, 31)
