"""Trebnic commands shared by both assistants."""
import json
import math
import re
from datetime import date


def string(description="", **rules):
    return {"type": "string", **({"description": description} if description else {}), **rules}


def integer(low, high=None):
    return {"type": "integer", "minimum": low, **({"maximum": high} if high is not None else {})}


def command(name, description, properties=None, required=()):
    return {"name": name, "description": description, "input_schema": {
        "type": "object", "properties": properties or {}, "required": list(required), "additionalProperties": False}}


TASK = integer(1, 2**53 - 1)
PROJECT = {"type": ["string", "null"], "minLength": 1,
           "description": "Use the ID from get_projects, or null for no project."}
DATE = {"type": ["string", "null"], "format": "date"}
TITLE = string(minLength=1, maxLength=500)
ESTIMATE = integer(1, 10080)
WHEN = {"days_ago": integer(0, date.max.toordinal() - 1), "ended_at": string("ISO local finish time; overrides days_ago.")}
FILTERS = {"project_id": PROJECT, "due_before": {**DATE, "description": "Inclusive end."},
           "due_after": {**DATE, "description": "Inclusive start."}}
PAGE = {"limit": integer(1, 100), "offset": integer(0)}
ID = {"task_id": TASK}
REPEAT = {"frequency": string(enum=["days", "weeks", "months"]), "interval": integer(1, 1000),
          "weekdays": {"type": "array", "items": integer(0, 6), "uniqueItems": True, "maxItems": 7},
          "from_completion": {"type": "boolean"}, "until": DATE}
TOOLS = [
    command("add_task", "Create a task with project_id, estimate and optional recurrence. "
            "due_date sets the first occurrence. Weekly weekdays (Monday=0) govern subsequent occurrences. Until is inclusive.",
            {"title": TITLE, "estimated_minutes": ESTIMATE, "due_date": DATE, "project_id": PROJECT, **REPEAT}, ["title"]),
    command("complete_task", "Complete a task, optionally recording work at a specified time.",
            {**ID, "duration_minutes": integer(0, date.max.toordinal() * 1440), **WHEN}, ["task_id"]),
    command("delete_task", "Permanently delete the task and its time entries.", ID, ["task_id"]),
    command("rename_task", "Rename a task.", {**ID, "new_title": TITLE}, ["task_id", "new_title"]),
    command("postpone_task", "Postpone one day. Undated reading stays undated.", ID, ["task_id"]),
    command("set_due_date", "Set a due date or clear it with null.", {**ID, "due_date": DATE}, ["task_id", "due_date"]),
    command("assign_project", "Move a task to a project, or unassign with null.",
            {**ID, "project_id": PROJECT}, ["task_id", "project_id"]),
    command("save_daily_note", "Save or replace the daily note.", {"date": string(format="date"), "content": string()},
            ["date", "content"]),
    command("get_recent_notes", "Read recent daily notes.", {"limit": integer(1, 100)}),
    command("get_tasks", "List pending tasks, optionally filtering by project and due date.", {**FILTERS, **PAGE}),
    command("get_done_tasks", "List completed tasks.", {**FILTERS, "limit": integer(1, 100)}),
    command("get_projects", "List project IDs, names, icons and colors."),
    command("get_project_tasks", "List one project's tasks. Null selects unassigned tasks. Follow next_offset.",
            {"project_id": PROJECT, "status": string(enum=["all", "pending", "completed"]), **PAGE}, ["project_id"]),
    command("create_project", "Create a project with an optional icon and color.",
            {"name": TITLE, "icon": string(minLength=1), "color": string("Hex project color, e.g. #2196f3.")}, ["name"]),
    command("set_recurrence", "Set a pending task's repeat rule. Weekdays use Monday=0. Until is inclusive.",
            {**ID, **REPEAT}, ["task_id", "frequency"]),
    command("clear_recurrence", "Stop recurrence and preserve the current due date.", ID, ["task_id"]),
    command("get_time_entries", "Page through work sessions.", {**ID, **PAGE}, ["task_id"]),
    command("log_time", "Record work without completing the task. Supply duration and unit, or duration_minutes.",
            {**ID, "duration": {"type": "number", "exclusiveMinimum": 0}, "unit": string(enum=["minutes", "hours"]),
             "duration_minutes": {"type": "number", "exclusiveMinimum": 0}, **WHEN}, ["task_id"]),
    command("add_task_note", "Append a note, preserving earlier task notes.",
            {**ID, "note": string(minLength=1, maxLength=4000)}, ["task_id", "note"]),
    command("add_draft", "Create a draft task.", {"title": TITLE, "project_id": PROJECT, "estimated_minutes": ESTIMATE}, ["title"]),
    command("get_drafts", "List draft tasks."),
    command("publish_draft", "Move a draft into the active task list.", ID, ["task_id"]),
    command("get_stats", "Read overall, daily and per-project statistics.", {"days": integer(1, 366)}),
]
SCHEMAS = {tool["name"]: tool["input_schema"] for tool in TOOLS}


def _validate(key, value, rule):
    kind = rule["type"]
    if isinstance(kind, list):
        if value is None and "null" in kind:
            return
        kind = kind[0]
    types = {"string": (str,), "integer": (int,), "number": (int, float), "array": (list,), "boolean": (bool,)}
    if type(value) not in types[kind] or ("enum" in rule and value not in rule["enum"]):
        raise ValueError(f"Invalid {key}")
    if kind in ("integer", "number"):
        if ((type(value) is float and not math.isfinite(value)) or
                ("minimum" in rule and value < rule["minimum"]) or
                ("maximum" in rule and value > rule["maximum"]) or
                ("exclusiveMinimum" in rule and value <= rule["exclusiveMinimum"])):
            raise ValueError(f"Invalid {key}")
    if kind == "string":
        if len(value.strip()) < rule.get("minLength", 0) or len(value) > rule.get("maxLength", len(value)):
            raise ValueError(f"Invalid {key}")
        if rule.get("format") == "date":
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                raise ValueError(f"Invalid {key}")
            date.fromisoformat(value)
    if kind == "array":
        if len(value) > rule["maxItems"]:
            raise ValueError(f"Invalid {key}")
        for item in value:
            _validate(key, item, rule["items"])
        if len(set(value)) != len(value):
            raise ValueError(f"Duplicate {key}")


def validate_arguments(name, args):
    schema = SCHEMAS.get(name)
    if schema is None or not isinstance(args, dict):
        raise ValueError("Invalid command")
    if set(schema["required"]) - args.keys() or args.keys() - schema["properties"].keys():
        raise ValueError(f"Invalid fields for {name}")
    for key, value in args.items():
        _validate(key, value, schema["properties"][key])
    if name == "add_task" and args.keys() & REPEAT.keys() and "frequency" not in args:
        raise ValueError("A repeat rule requires frequency")


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Export the assistant catalog for the Sites connector.")
    parser.add_argument("destination", type=Path)
    parser.parse_args().destination.write_text(json.dumps(TOOLS, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
