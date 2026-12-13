import uuid
import re
from typing import Optional

from database import db
from i18n import t
from models.entities import AppState, Project
from registry import registry, Services
from services.crypto import LOCKED_PLACEHOLDER


def suggest_project(task, state):
    if task.project_id or task.title == LOCKED_PLACEHOLDER:
        return None
    title = task.title.strip().casefold()
    prefix = re.split(r"\s+[—–-]\s+|:\s+", title, maxsplit=1)[0]
    projects = {p.id: p for p in state.projects if p.name != LOCKED_PLACEHOLDER}
    for project in projects.values():
        if prefix == project.name.strip().casefold():
            return project
    matches = {other.project_id for other in (*state.tasks, *state.done_tasks)
               if other.project_id in projects and (other.title.strip().casefold() == title
               or (task.series_id and other.series_id == task.series_id))}
    return projects[matches.pop()] if len(matches) == 1 else None


class ProjectService:
    """Service for project operations.

    Handles project CRUD operations with database persistence.
    All data operations are async.
    """

    def __init__(self, state: AppState) -> None:
        self.state = state

    def validate_project_name(self, name: str, editing_id: Optional[str] = None) -> Optional[str]:
        """Validate a project name.

        Returns an error message if invalid, None if valid.
        """
        if not name:
            return t("name_required")
        for p in self.state.projects:
            if p.name.lower() == name.lower() and p.id != editing_id:
                return t("project_already_exists")
        return None

    def generate_project_id(self, name: str) -> str:
        """Generate a unique project ID."""
        return str(uuid.uuid4())[:8]

    async def save_project(self, project: Project) -> None:
        """Save a project to the database."""
        project.color = await db.save_project(project.to_dict())

    async def list_project_tasks(self, project_id: str) -> list[dict]:
        rows = await db.load_tasks_filtered(project_ids=[project_id], is_draft=None)
        return sorted(rows, key=lambda row: row["is_done"])

    async def delete_project(self, project_id: str, *, keep_tasks: bool = False) -> int:
        """Remove the project and return the number of tasks detached or deleted."""
        timer = registry.get(Services.TIMER)
        if timer is not None and not keep_tasks:
            await timer.finish_matching(lambda active: active.project_id == project_id)
        count = await db.delete_project(project_id, keep_tasks=keep_tasks)
        self.state.projects[:] = [p for p in self.state.projects if p.id != project_id]
        self.state.selected_projects.discard(project_id)
        if keep_tasks:
            tasks = self.state.tasks + self.state.done_tasks
            if timer is not None and timer.active_task is not None:
                tasks.append(timer.active_task)
            for task in tasks:
                if task.project_id == project_id:
                    task.project_id = None
                    task.saved_metadata["project_id"] = None
        else:
            for group in (self.state.tasks, self.state.done_tasks):
                group[:] = [task for task in group if task.project_id != project_id]
        return count
