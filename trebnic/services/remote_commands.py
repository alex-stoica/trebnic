import json

from database import db, _decrypt_field
from events import AppEvent, event_bus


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
            key = "remote_command:" + command_id
            unknown = {"status": "uncertain", "error": "Execution was interrupted. Check the task list before retrying."}
            previous = await db.reserve_remote_command(key, json.dumps(unknown))
            if previous is not None:
                return json.loads(_decrypt_field(previous, f"settings.value:{key}"))
            try:
                result = await self.dispatch(command["name"], command.get("arguments", {}))
            except (ValueError, TypeError, KeyError) as exc:
                result = {"status": "failed", "error": str(exc)}
            except Exception:
                result = unknown
            await db.set_setting(key, json.dumps(result), encrypt=True)
            event_bus.emit(AppEvent.REFRESH_UI)
            return result

    async def dispatch(self, name, args):
        result, _ = await self.api.assistant_commands.run(name, args, self.api.state)
        response = {"status": "applied", **result}
        if "task_id" in args:
            response["task_id"] = args["task_id"]
        elif name in ("add_task", "add_draft"):
            response["task_id"] = result["id"]
        return response
