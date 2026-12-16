import json
from contextlib import contextmanager, nullcontext

from database import db
from events import AppEvent, event_bus
from registry import Services, registry
from services.assistant_catalog import validate_arguments


@contextmanager
def _stage_state(state, task_id):
    tasks, done, projects = state.tasks[:], state.done_tasks[:], state.projects[:]
    task = state.get_task_by_id(task_id) if task_id is not None else None
    original = vars(task).copy() if task else None
    try:
        with event_bus.defer():
            yield
    except BaseException:
        state.tasks[:], state.done_tasks[:], state.projects[:] = tasks, done, projects
        if task:
            vars(task).update(original)
        raise


class RemoteCommands:
    def __init__(self, api, is_locked):
        self.api = api
        self.is_locked = is_locked

    async def execute(self, command):
        async with db.generation_lock:
            if self.is_locked():
                return {"status": "locked", "error": "Unlock Trebnic to apply this command."}
            command_id = command["id"]
            if not isinstance(command_id, str) or not command_id.strip() or len(command_id) > 100:
                raise ValueError("Invalid command ID")
            name, args = command["name"], command.get("arguments", {})
            try:
                validate_arguments(name, args)
                if name.startswith("get_"):
                    return await self.dispatch(name, args)
                async with self.api.assistant_commands.lock:
                    return await self._write("remote_command:" + command_id, name, args)
            except (ValueError, TypeError, KeyError, OverflowError) as exc:
                return {"status": "failed", "error": str(exc)}

    async def _write(self, key, name, args):
        task_id = args.get("task_id")
        timer = registry.get(Services.TIMER) if name in ("complete_task", "delete_task") else None
        if timer and (previous := await db.remote_receipt(key)) is not None:
            return previous
        scope = timer.reserve_finish(task_id) if timer else nullcontext()
        async with scope as stage:
            with _stage_state(self.api.state, task_id):
                async with db.command_transaction():
                    previous = await db.remote_receipt(key)
                    if previous is not None:
                        return previous
                    if stage:
                        await stage()
                    result, _ = await self.api.assistant_commands.dispatch(name, args, self.api.state)
                    response = self._response(name, args, result)
                    await db.set_setting(key, json.dumps(response), encrypt=True)
        event_bus.emit(AppEvent.REFRESH_UI)
        return response

    async def dispatch(self, name, args):
        result, _ = await self.api.assistant_commands.run(name, args, self.api.state)
        return self._response(name, args, result)

    @staticmethod
    def _response(name, args, result):
        response = {"status": "applied", **result}
        if "task_id" in args:
            response["task_id"] = args["task_id"]
        elif name in ("add_task", "add_draft"):
            response["task_id"] = result["id"]
        return response
