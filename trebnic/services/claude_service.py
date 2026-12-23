"""Claude AI chat service for natural-language task management.

Communicates with the Claude Messages API via httpx. Defines tools that map
to TrebnicAPI methods and handles the tool_use loop internally so callers
receive a final text response.
"""
import asyncio
import json
import logging
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

import httpx

from api import TrebnicAPI
from config import PROJECT_COLORS
from database import db, _decrypt_field
from database.helpers import CHAT_API_KEY_SETTING as SETTING_KEY
from i18n import LANGUAGES, get_language, t
from models.entities import AppState
from services.assistant_catalog import TOOLS
from services import chat_session

logger = logging.getLogger(__name__)

API_URL = "https://api.anthropic.com/v1/messages"
MODEL = "claude-haiku-4-5-20251001"
MAX_TOKENS = 1024
TEMPERATURE = 0.5
TIMEOUT_SECONDS = 30


def _build_system_prompt(state: AppState) -> str:
    """Build a context-rich system prompt for Claude."""
    today = date.today().isoformat()

    project_lines = []
    for p in state.projects:
        project_lines.append(f"  - {p.icon} {p.name} (id: \"{p.id}\")")
    projects_str = "\n".join(project_lines) if project_lines else "  (none)"

    color_names = ", ".join(c["name"] for c in PROJECT_COLORS[:8])

    return (
        "You are Relu, Trebnic's task assistant. "
        f"Reply in {LANGUAGES[get_language()]['name']} unless the user asks for another language. "
        f"Today is {today}.\n\n"
        f"The user's projects:\n{projects_str}\n\n"
        f"They have {len(state.tasks)} pending tasks.\n\n"
        "Use the provided tools to manage tasks. When adding tasks, "
        "pick the most relevant project based on the task description. "
        "If unsure about a project, ask the user. "
        "Dates use YYYY-MM-DD format.\n\n"
        f"Available project colors: {color_names}\n\n"
        "Be concise — this is a mobile chat interface."
    )


async def save_api_key(key: str) -> None:
    """Save API key, encrypting it if encryption is enabled."""
    chat_session.invalidate()
    try:
        await db.set_setting(SETTING_KEY, key, encrypt=True)
    finally:
        chat_session.invalidate()


async def load_api_key() -> Optional[str]:
    """Load and decrypt the API key. Returns None if not set."""
    raw = await db.get_setting(SETTING_KEY)
    if not raw:
        return None
    decrypted = _decrypt_field(raw, f"settings.value:{SETTING_KEY}")
    return decrypted


# ── Standalone helpers ────────────────────────────────────────────────────

async def refine_note(content: str, instruction: str) -> str:
    """Refine without tools. Require a key and complete HTTP response."""
    epoch = chat_session.epoch()
    api_key = await load_api_key()
    if epoch != chat_session.epoch():
        raise asyncio.CancelledError
    if not api_key:
        raise ValueError(t("api_key_required"))

    system = (
        "You are a writing assistant. The user will give you a note and an instruction. "
        "Apply the instruction to the note and return ONLY the refined note text. "
        "Do not add any commentary, explanation, or meta-text. "
        "Preserve the original language and markdown formatting."
    )

    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        resp = await chat_session.send(client.post,
            API_URL,
            json={
                "model": MODEL,
                "max_tokens": 8192,
                "temperature": TEMPERATURE,
                "system": system,
                "messages": [
                    {"role": "user", "content": f"Note:\n{content}\n\nInstruction: {instruction}"},
                ],
            },
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
        )
        resp.raise_for_status()
        try:
            data = resp.json()
            blocks = data["content"]
            if data["stop_reason"] == "end_turn" and isinstance(blocks, list):
                text = "".join(b["text"] for b in blocks if b["type"] == "text")
                if text.strip():
                    return text
        except (ValueError, KeyError, TypeError):
            pass
        raise ValueError(t("refine_incomplete"))


# ── Service ──────────────────────────────────────────────────────────────

class ClaudeService:
    """Handles communication with the Claude Messages API."""

    def __init__(self, api: TrebnicAPI) -> None:
        self._api = api

    async def chat(
        self,
        messages: List[Dict[str, Any]],
        state: AppState,
    ) -> Tuple[str, List[Dict[str, str]]]:
        """Send a conversation to Claude and handle tool_use loops.

        Returns:
            The reply and action records with a label key and detail.

        Raises:
            ValueError: If API key is not configured.
            httpx.HTTPStatusError: On API errors (4xx/5xx).
            httpx.TimeoutException: On request timeout.
        """
        epoch, generation = chat_session.epoch(), db.data_generation

        def check():
            if epoch != chat_session.epoch() or generation != db.data_generation:
                raise asyncio.CancelledError

        api_key = await load_api_key()
        check()
        if not api_key:
            raise ValueError(t("api_key_required"))

        system_prompt = _build_system_prompt(state)
        tool_actions: List[Dict[str, str]] = []
        conversation = list(messages)

        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            for _ in range(10):  # Safety limit on tool loops
                payload = {
                    "model": MODEL,
                    "max_tokens": MAX_TOKENS,
                    "temperature": TEMPERATURE,
                    "system": system_prompt,
                    "messages": conversation,
                    "tools": TOOLS,
                }

                check()
                resp = await chat_session.send(client.post,
                    API_URL,
                    json=payload,
                    headers={
                        "x-api-key": api_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                )
                check()
                resp.raise_for_status()
                data = resp.json()

                stop_reason = data.get("stop_reason", "end_turn")
                content_blocks = data.get("content", [])

                text_parts = []
                tool_uses = []
                for block in content_blocks:
                    if block["type"] == "text":
                        text_parts.append(block["text"])
                    elif block["type"] == "tool_use":
                        tool_uses.append(block)

                if stop_reason != "tool_use" or not tool_uses:
                    return "\n".join(text_parts), tool_actions

                conversation.append({
                    "role": "assistant", "content": content_blocks,
                })

                tool_results = []
                for tu in tool_uses:
                    check()
                    result_str, action = await self._execute_tool(
                        tu["name"], tu["input"], state, check=check,
                    )
                    if action:
                        tool_actions.append(action)
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": tu["id"],
                        "content": result_str,
                    })

                conversation.append({
                    "role": "user", "content": tool_results,
                })

        return t("chat_incomplete"), tool_actions

    async def _execute_tool(
        self,
        name: str,
        args: Dict[str, Any],
        state: AppState, *, check=None,
    ) -> Tuple[str, Optional[Dict[str, str]]]:
        try:
            return await self._dispatch(name, args, state, check=check)
        except Exception as exc:
            logger.warning("Tool failure: %s", type(exc).__name__)
            return json.dumps({"error": "Command failed"}), None

    async def _dispatch(self, name, args, state, *, check=None):
        if name == "set_due_date":
            args = {"due_date": None, **args}
        result, action = await self._api.assistant_commands.run(name, args, state, check=check)
        if name == "set_due_date" and result["due_date"] is None:
            result = {**result, "due_date": "none"}
        return json.dumps(result, ensure_ascii=False), action
