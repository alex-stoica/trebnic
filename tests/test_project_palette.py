import asyncio

from api import TrebnicAPI
from config import PROJECT_COLORS
from database import db
from project_colors import available_color, color_key
from services.project_service import suggest_project
from models.entities import Task


async def test_project_colors_unique_on_simultaneous_create_edit_and_restore(services):
    api = TrebnicAPI(services)
    one, two = await asyncio.gather(api.create_project("One", color="#FE12AE"), api.create_project("Two", color="#fe12ae"))
    assert color_key(one.color) != color_key(two.color)
    one.color = two.color
    await services.project.save_project(one)
    snapshot = await api.export_data()
    selected = {p["id"]: p for p in snapshot["projects"]}
    selected[one.id]["color"] = selected[two.id]["color"].upper()
    await api.import_data(snapshot)
    projects = await db.load_projects()
    assert len({color_key(p["color"]) for p in projects}) == len(projects)
    assert {p["id"] for p in projects} == set(selected)


async def test_migration_reserves_existing_colors_and_is_stable(services):
    async with db._get_connection() as conn:
        await conn.execute("DROP INDEX idx_projects_color")
        await conn.execute("INSERT INTO projects VALUES ('extra','Extra','','#2196F3')")
        await conn.commit()
    db._initialized = False
    await db.init_db()
    after = {p["id"]: p["color"] for p in await db.load_projects()}
    assert after["personal"] == "#2196f3" and after["work"] == "#9c27b0"
    assert len(set(map(color_key, after.values()))) == len(after)
    db._initialized = False
    await db.init_db()
    assert {p["id"]: p["color"] for p in await db.load_projects()} == after
    used = {c["value"].lower() for c in PROJECT_COLORS}
    assert {"#c0c0c0", "#ff2800", "#ad8627", "#0ea982", "#a21846"} <= used
    assert len(used) == len(PROJECT_COLORS) and available_color(used) not in used


async def test_history_suggestion_and_assignment_preserve_completion(services):
    api = TrebnicAPI(services)
    sample = await api.add_task("Gym", project_id="sport")
    task = await api.add_task("Gym")
    await api.complete_task(task)
    before = await db.load_task_by_id(task.id)
    assert suggest_project(task, services.state).id == "sport"
    assert suggest_project(Task("Work — report", 0, 0, None, None), services.state).id == "work"
    assert (await db.load_task_by_id(task.id))["project_id"] is None
    await services.task.assign_project(task, "sport")
    after = await db.load_task_by_id(task.id)
    assert after == before | {"project_id": "sport"}
    assert not suggest_project(task, services.state)
    await services.task.assign_project(sample, "personal")
    assert not suggest_project(Task("Gym", 0, 0, None, None), services.state)
