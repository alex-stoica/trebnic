import re
import uuid
from typing import Optional

from database import db
from services.crypto import LOCKED_PLACEHOLDER
from i18n import t
from models.entities import AppState, Project
from registry import registry, Services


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
               if other.project_id in projects and other.title.strip().casefold() == title}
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

    async def delete_project(self, project_id: str) -> int:
        """Delete a project and all its tasks.

        Returns count of tasks deleted.
        """
        timer = registry.get(Services.TIMER)
        if timer is not None:
            await timer.finish_matching(lambda active: active.project_id == project_id)
        count = await db.delete_project(project_id)
        self.state.projects = [p for p in self.state.projects if p.id != project_id]
        return count
