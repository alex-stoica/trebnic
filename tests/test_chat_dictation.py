import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from ui.pages import chat_view


@pytest.fixture
def chat(monkeypatch):
    monkeypatch.setattr(chat_view, "STT_AVAILABLE", False)
    view = chat_view.ChatView(Mock(), Mock(), Mock(), Mock(), Mock())
    view._input_field = Mock(value="")
    view._stt = AsyncMock()
    monkeypatch.setattr(chat_view, "STT_AVAILABLE", True)
    return view


def result(chat, text, final=False):
    chat._on_stt_result(SimpleNamespace(data=json.dumps({"text": text, "final": final})))


@pytest.mark.parametrize("draft, prefix", [
    ("", ""), ("Scris", "Scris "), ("Scris  ", "Scris  "), ("Scris\n", "Scris\n"),
])
async def test_dictation_refines_only_the_current_transcript(chat, draft, prefix):
    chat._input_field.value = draft
    await chat._on_mic_tap()
    result(chat, "un")
    assert chat._input_field.value == prefix + "un"
    result(chat, "un test")
    assert chat._input_field.value == prefix + "un test"
    await chat._on_mic_tap()
    chat._stt.stop.assert_awaited_once()
    chat._on_stt_status(SimpleNamespace(data='{"status":"notListening"}'))
    result(chat, "un text.", final=True)
    assert chat._input_field.value == prefix + "un text."
    result(chat, "duplicat", final=True)
    assert chat._input_field.value == prefix + "un text."
    await chat._on_mic_tap()
    result(chat, "Mai departe.", final=True)
    assert chat._input_field.value == prefix + "un text. Mai departe."


async def test_empty_result_and_manual_corrections_preserve_the_draft(chat):
    chat._input_field.value = "Text"
    await chat._on_mic_tap()
    result(chat, "", final=True)
    assert chat._input_field.value == "Text"
    await chat._on_mic_tap()
    result(chat, "adăugat")
    chat._input_field.value = "Text corectat"
    result(chat, "rescris", final=True)
    assert chat._input_field.value == "Text corectat"


async def test_late_result_after_send_leaves_next_message_empty(chat):
    chat._input_field.value = "Gata"
    await chat._on_mic_tap()
    result(chat, "azi")
    chat.claude_service.chat = AsyncMock(return_value=("OK", []))
    await chat._on_send()
    result(chat, "azi.", final=True)
    assert chat._messages[0]["content"] == "Gata azi"
    assert chat._input_field.value == ""


async def test_sending_during_mic_initialization_cancels_pending_listen(chat):
    initializing, ready = asyncio.Event(), asyncio.Event()

    async def initialize():
        initializing.set()
        await ready.wait()
        return True

    chat._input_field.value = "Gata"
    chat._stt.initialize.side_effect = initialize
    chat.claude_service.chat = AsyncMock(return_value=("OK", []))
    starting = asyncio.create_task(chat._on_mic_tap())
    await initializing.wait()
    await chat._on_send()
    ready.set()
    await starting
    chat._stt.listen.assert_not_awaited()
    assert not chat._stt_listening
