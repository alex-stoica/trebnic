from unittest.mock import Mock

import flet as ft
import pytest

import i18n
from api import TrebnicAPI
from database import DatabaseError, db
from i18n import t
from services.logic import TaskService
from ui.dialogs.project_dialogs import ProjectDialogs


@pytest.mark.parametrize("keep", [True, False])
@pytest.mark.parametrize("language", ["ro", "en"])
async def test_project_deletion_choices_preserve_other_projects(services, keep, language, monkeypatch):
    monkeypatch.setattr(i18n, "_current_language", language)
    api = TrebnicAPI(services)
    project = await api.create_project("Example")
    pending = await api.add_task("Pending", project_id=project.id, estimated_seconds=600)
    done = await api.add_task("Done", project_id=project.id)
    other = await api.add_task("Unrelated", project_id="work")
    await api.log_time(done, 180)
    await api.complete_task(done)
    await services.task.refresh_state_tasks()
    services.state.selected_projects.add(project.id)

    form = ProjectDialogs(Mock(), services.state, services.project, Mock())
    form._dialog = Mock()
    form._dialog.content.disabled = False
    services.state.editing_project_id = project.id
    await form._confirm_delete(None)
    header, preview, choices, _ = form._dialog.content.content.controls
    assert form._dialog.title.value == t("delete_named_project").format(name="Example")
    assert header.value == t("project_attached_tasks").format(count=2)
    assert [row.content.controls[1].value for row in preview.content.controls] == ["Pending", "Done"]
    assert [row.title.value for row in choices.content.controls] == [
        t("project_keep_tasks"), t("project_delete_tasks"),
    ]
    assert choices.value == "keep"
    choices.value = "keep" if keep else "delete"
    await form._dialog.actions[-1].on_click(None)

    assert services.state.get_project_by_id(project.id) is None
    assert project.id not in services.state.selected_projects
    assert (await db.load_task_by_id(other.id))["project_id"] == "work"
    assert form._dialog is None
    for task in (pending, done):
        row = await db.load_task_by_id(task.id)
        assert (row is not None) == keep
        stored = services.state.get_task_by_id(task.id)
        if keep:
            assert row["project_id"] is None and stored.project_id is None
            assert stored.saved_metadata["project_id"] is None
        else:
            assert stored is None
    entries = await services.time_entry.load_time_entries_for_task(done.id)
    assert len(entries) == int(keep)
    if keep:
        assert (await db.load_task_by_id(done.id))["spent_seconds"] == 180
        assert (await db.load_task_by_id(pending.id))["estimated_seconds"] == 600


async def test_empty_and_scrollable_project_previews(services, monkeypatch):
    monkeypatch.setattr(ft.AlertDialog, "update", Mock())
    api = TrebnicAPI(services)
    project = await api.create_project("Preview")
    form = ProjectDialogs(Mock(), services.state, services.project, Mock())
    form.open(project)
    await form._confirm_delete(None)
    assert [item.value for item in form._dialog.content.content.controls] == [
        t("project_no_tasks"), "",
    ]
    assert form._dialog.scrollable

    for index in range(10):
        await api.add_task(f"Item {index}", project_id=project.id)
    draft = await api.add_task("Draft", project_id=project.id)
    await db.save_task({**draft.to_dict(), "is_draft": 1})
    form.open(project)
    await form._confirm_delete(None)
    header, preview, _, _ = form._dialog.content.content.controls
    assert header.value == t("project_attached_tasks").format(count=11)
    assert isinstance(preview.content, ft.ListView) and preview.content.scroll == ft.ScrollMode.ALWAYS
    assert preview.height < 38 * len(preview.content.controls)
    assert preview.content.controls[-1].content.controls[1].value == "Draft"


async def test_removing_last_project_survives_restart(services):
    api = TrebnicAPI(services)
    item = await api.add_task("Keep me", project_id="work")
    for project in list(services.state.projects):
        await services.project.delete_project(project.id, keep_tasks=True)
    state = await TaskService.load_state_async()
    assert not state.projects and state.get_task_by_id(item.id).project_id is None


@pytest.mark.parametrize("keep", [True, False])
async def test_failed_project_deletion_rolls_back_task_changes(services, keep):
    api = TrebnicAPI(services)
    item = await api.add_task("Keep me", project_id="work")
    await api.log_time(item, 60)
    async with db._transaction() as conn:
        await conn.execute("CREATE TRIGGER reject_delete BEFORE DELETE ON projects "
                           "BEGIN SELECT RAISE(ABORT, 'simulate failure'); END")
    with pytest.raises(DatabaseError):
        await services.project.delete_project("work", keep_tasks=keep)
    assert services.state.get_project_by_id("work")
    assert (await db.load_task_by_id(item.id))["project_id"] == "work"
    assert len(await services.time_entry.load_time_entries_for_task(item.id)) == 1


async def test_renaming_from_the_editor_preserves_the_project_and_its_tasks(services):
    api = TrebnicAPI(services)
    project = await api.create_project("Example")
    task = await api.add_task("Keep me", project_id=project.id)
    form = ProjectDialogs(Mock(), services.state, services.project, Mock())
    form.open(project)
    name = form._dialog.content.content.controls[0]
    assert name.value == project.name and name.label == t("project_name")
    name.value, form._icon = "Renamed", "🪢"
    await name.on_submit(None)
    assert (project.name, project.icon) == ("Renamed", "🪢")
    saved = next(p for p in await db.load_projects() if p["id"] == project.id)
    assert (saved["name"], saved["icon"]) == ("Renamed", "🪢")
    assert (await db.load_task_by_id(task.id))["project_id"] == project.id
