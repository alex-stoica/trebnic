import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import flet as ft
import pytest

from ui.pages import chat_view


@pytest.fixture
def chat(connect_voice, monkeypatch):
    monkeypatch.setattr(ft.TextField, 'update', lambda self: None)
    view = chat_view.ChatView(Mock(), Mock(), Mock(), Mock(), Mock())
    view._input_field = ft.TextField(value="")
    connect_voice(view)
    return view


@pytest.mark.parametrize("draft, prefix", [
    ("", ""), ("Scris", "Scris "), ("Scris  ", "Scris  "), ("Scris\n", "Scris\n"),
])
async def test_dictation_refines_only_the_current_transcript(chat, draft, prefix):
    chat._input_field.value = draft
    await chat._on_mic_tap()
    chat.emit("un")
    assert chat._input_field.value == prefix + "un"
    chat.emit("un test")
    assert chat._input_field.value == prefix + "un test"
    await chat._on_mic_tap()
    chat.voice.service.stop.assert_awaited_once()
    chat.voice.service.on_status(SimpleNamespace(data='{"status":"notListening"}'))
    chat.emit("un text.", final=True)
    assert chat._input_field.value == prefix + "un text."
    chat.emit("duplicat", final=True)
    assert chat._input_field.value == prefix + "un text."
    await chat._on_mic_tap()
    chat.emit("Mai departe.", final=True)
    assert chat._input_field.value == prefix + "un text. Mai departe."


async def test_empty_result_and_manual_corrections_preserve_the_draft(chat):
    chat._input_field.value = "Text"
    await chat._on_mic_tap()
    chat.emit("", final=True)
    assert chat._input_field.value == "Text"
    await chat._on_mic_tap()
    chat.emit("adăugat")
    chat._input_field.value = "Text corectat"
    chat.emit("rescris", final=True)
    assert chat._input_field.value == "Text corectat"


async def test_late_result_after_send_leaves_next_message_empty(chat):
    chat._input_field.value = "Gata"
    await chat._on_mic_tap()
    chat.emit("azi")
    chat.claude_service.chat = AsyncMock(return_value=("OK", []))
    await chat._on_send()
    chat.emit("azi.", final=True)
    assert chat._messages[0]["content"] == "Gata azi"
    assert chat._input_field.value == ""


async def test_voice_focus_once_and_cancel_during_focus(chat, monkeypatch):
    field = chat._input_field
    monkeypatch.setattr(ft.TextField, "parent", property(lambda _: chat))
    field.focus = AsyncMock()
    await chat._on_mic_tap()
    chat.emit("first")
    chat.emit("first second", final=True)
    field.focus.assert_awaited_once()
    field.focus.side_effect = chat.voice.cancel
    await chat._on_mic_tap()
    chat.voice.service.dictate.assert_awaited_once()
    assert chat.voice.field is None


async def test_sending_during_mic_initialization_cancels_pending_listen(chat):
    initializing, ready = asyncio.Event(), asyncio.Event()

    async def initialize():
        initializing.set()
        await ready.wait()
        return True

    chat._input_field.value = "Gata"
    chat.voice.service.initialize = AsyncMock(side_effect=initialize)
    chat.claude_service.chat = AsyncMock(return_value=("OK", []))
    starting = asyncio.create_task(chat._on_mic_tap())
    await asyncio.wait_for(initializing.wait(), 2)
    await chat._on_send()
    ready.set()
    await starting
    chat.voice.service.dictate.assert_not_awaited()
    assert chat.voice.field is None


async def test_switching_fields_cancels_the_previous_session(chat):
    await chat._on_mic_tap()
    chat.emit("draft")
    other = ft.TextField(value="Note")
    await chat.voice.toggle(other, None)
    chat.voice.service.cancel.assert_awaited_once()
    assert chat._input_field.value == ""
    chat.emit("text", final=True)
    assert other.value == "Note text"
    assert chat.voice.field is None


async def test_key_rotation_cancels_pending_tool_request(services, monkeypatch):
    from services import claude_service as cs

    started = asyncio.Event()
    client = AsyncMock()
    client.__aenter__.return_value = client
    monkeypatch.setattr(cs.httpx, "AsyncClient", lambda **kw: client)

    async def delayed(*args, **kwargs):
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            return Mock(json=lambda: {"stop_reason": "tool_use", "content": [
                {"type": "tool_use", "name": "get_tasks", "id": "request", "input": {}}
            ]})

    client.post.side_effect = delayed
    service = cs.ClaudeService(Mock())
    service._execute_tool = AsyncMock()
    await cs.save_api_key("A")
    request = asyncio.create_task(service.chat([], services.state))
    await asyncio.wait_for(started.wait(), 2)
    await cs.save_api_key("B")
    await cs.save_api_key("A")
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(request, 2)
    service._execute_tool.assert_not_awaited()
    client.post.assert_awaited_once()


async def test_reopening_chat_discards_pending_reply(chat):
    pending = asyncio.get_running_loop().create_future()
    chat.claude_service.chat = lambda *_: pending
    chat._input_field.value = "old"
    chat._add_bubble = Mock()
    chat._set_loading = Mock()
    sending = asyncio.create_task(chat._on_send())
    await asyncio.sleep(0)
    assert chat._messages
    chat.build()
    pending.set_result(("old reply", []))
    await sending
    assert not chat._messages
    chat._add_bubble.assert_called_once()
    chat._set_loading.assert_called_once_with(True)
