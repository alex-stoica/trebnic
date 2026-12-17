import asyncio
import json
import socket
import ssl
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import flet as ft
import httpx
import pytest

from i18n import t
from services.chatgpt_bridge import BridgeError, ChatGPTBridge, connection_notice


@pytest.fixture
def relay(tmp_path, monkeypatch):
    monkeypatch.setenv("FLET_APP_STORAGE_DATA", str(tmp_path))
    vault = {}
    storage = SimpleNamespace(
        get=AsyncMock(side_effect=vault.get),
        set=AsyncMock(side_effect=vault.__setitem__),
        remove=AsyncMock(side_effect=lambda key: vault.pop(key, None)),
    )
    monkeypatch.setattr("services.chatgpt_bridge.SecureStorage", lambda: storage)
    polled = asyncio.Event()

    def handle(request):
        assert request.url == "https://relay.example/api/device"
        assert request.headers["OAI-Sites-Authorization"] == "Bearer fixture"
        if json.loads(request.content)["action"] == "ping":
            return httpx.Response(200, json={"service": "trebnic-bridge"})
        polled.set()
        return httpx.Response(200, json={"commands": []})

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(handle), **kw))
    return polled


def new_bridge(platform=ft.PagePlatform.WINDOWS):
    return ChatGPTBridge(SimpleNamespace(platform=platform), None, lambda: False)


@pytest.mark.parametrize(("cause", "key"), [
    (socket.gaierror(-2, "private detail"), "bridge_dns_error"),
    (ssl.SSLCertVerificationError(1, "private detail"), "bridge_tls_error"),
    (httpx.ReadTimeout("private detail"), "bridge_timeout_error"),
    (ConnectionRefusedError(111, "private detail"), "bridge_network_error"),
])
def test_network_errors_are_actionable_and_redacted(cause, key, caplog):
    wrapper = httpx.ConnectError("private detail")
    wrapper.__cause__ = cause
    assert connection_notice(wrapper) == t(key)
    assert key in caplog.text and "private detail" not in caplog.text


@pytest.mark.parametrize("code", [401, 403, 404, 503])
def test_http_errors_only_expose_status_code(code, caplog):
    request = httpx.Request("POST", "https://private.example", headers={"Authorization": "Bearer private-value"})
    response = httpx.Response(code, request=request, text="private response")
    with pytest.raises(httpx.HTTPStatusError) as error:
        response.raise_for_status()
    key = "bridge_auth_error" if code in (401, 403) else "bridge_http_error"
    assert connection_notice(error.value) == f"{t(key)} (HTTP {code})"
    assert "private" not in caplog.text


def test_native_permission_notice_is_distinct():
    assert connection_notice(BridgeError("bridge_permission")) == t("bridge_permission")


async def test_reopens_only_after_explicit_connect(relay, tmp_path):
    path = tmp_path / ".chatgpt-bridge.json"
    path.write_text(json.dumps({"url": "https://relay.example", "token": "fixture"}))
    bridge = new_bridge()
    await bridge.resume()
    assert not bridge.running
    assert not path.exists()
    await bridge.start(bridge.url, bridge.token)
    assert not path.exists() and not path.with_suffix(".tmp").exists()
    await asyncio.wait_for(relay.wait(), 1)
    assert bridge.status == "bridge_connected"
    await bridge.close()

    reopened = new_bridge()
    relay.clear()
    await asyncio.gather(reopened.resume(), reopened.resume())
    await asyncio.wait_for(relay.wait(), 1)
    assert reopened.running
    await reopened.stop()
    await reopened.resume()
    assert not reopened.running
    assert not reopened.token
    assert await reopened._storage.get(reopened._key) is None
    await reopened.close()


async def test_android_resumes_without_permission_prompt_or_hourly_stop(relay):
    bridge = new_bridge(ft.PagePlatform.ANDROID)
    service = bridge.runner.service
    service.resume_allowed = AsyncMock(return_value=True)
    service.request_permissions = AsyncMock(return_value=True)
    service.start_foreground_service = AsyncMock()
    service.stop_foreground_service = AsyncMock()
    await bridge.start("https://relay.example", "fixture")
    await asyncio.wait_for(relay.wait(), 1)
    assert not service.start_foreground_service.call_args.kwargs.get("enable_cpu_lock")
    await bridge.runner.stop()
    relay.clear()
    await bridge.resume()
    await asyncio.wait_for(relay.wait(), 1)
    service.request_permissions.assert_awaited_once()
    assert service.start_foreground_service.await_count == 2
    await bridge.runner.stop()
    service.resume_allowed.return_value = False
    await bridge.resume()
    assert not bridge.running
    service.resume_allowed.return_value = True
    bridge._until = 1
    await bridge.resume()
    assert not bridge.running
    await bridge.close()
    await bridge.resume()
    assert not bridge.running


async def test_temporary_network_failure_recovers_on_reopened_bridge(relay, monkeypatch):
    first = new_bridge()
    await first.start("https://relay.example", "fixture")
    await first.close()
    reopened = new_bridge()
    transport = httpx.AsyncClient
    attempts = 0
    restored = asyncio.Event()

    class UnavailableOnce:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

        async def post(self, url, **kwargs):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise httpx.ConnectError("offline")
            restored.set()
            async with transport() as client:
                return await client.post(url, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", Mock(return_value=UnavailableOnce()))
    await reopened.resume()
    await asyncio.wait_for(restored.wait(), 5)
    assert reopened.status == "bridge_connected"
    await reopened.close()

async def test_storage_failure_does_not_write_cleartext(relay, tmp_path):
    bridge = new_bridge()
    bridge._storage.set.side_effect = OSError("unavailable")
    with pytest.raises(OSError):
        await bridge.start("https://relay.example", "fixture")
    assert not bridge.running and not list(tmp_path.iterdir())


async def test_legacy_migration_requires_verified_write(relay, tmp_path):
    path = tmp_path / ".chatgpt-bridge.json"
    path.write_text(json.dumps({"url": "https://relay.example", "token": "fixture"}))
    bridge = new_bridge()
    bridge._storage.set.side_effect = None
    await bridge.resume()
    assert bridge.status == "bridge_storage_error"
    assert path.exists() and not bridge.running


@pytest.mark.parametrize("raw", [True, False])
async def test_poll_survives_temporary_storage_failure(relay, monkeypatch, raw):
    import sqlite3
    from database import DatabaseError

    bridge = new_bridge()
    bridge.url = "https://relay.example"
    bridge.token = "fixture"
    cmd = {"name": "get_tasks", "id": "retry"}
    error = sqlite3.OperationalError("locked") if raw else DatabaseError("busy")
    bridge.commands.execute = AsyncMock(side_effect=[error, {"status": "applied"}])
    sent = asyncio.Event()
    real_sleep = asyncio.sleep

    async def tick(_):
        await real_sleep(0)

    async def post(url, **kwargs):
        if kwargs["json"]["action"] == "result":
            assert kwargs["json"]["result"] == {"status": "applied"}
            sent.set()
            await asyncio.Event().wait()
        return Mock(json=lambda: {"commands": [cmd]})

    client = Mock()
    client.__aenter__ = AsyncMock(return_value=SimpleNamespace(post=post))
    client.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client)
    monkeypatch.setattr(asyncio, "sleep", tick)
    task = asyncio.create_task(bridge.listen())
    try:
        await asyncio.wait_for(sent.wait(), 2)
        assert not task.done() and bridge.commands.execute.await_count == 2
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.parametrize("name", ["get_tasks", "add_task"])
@pytest.mark.parametrize("second_status", [200, 413])
async def test_oversized_result_does_not_block_queue(relay, monkeypatch, name, second_status):
    bridge = new_bridge()
    bridge.url = "https://relay.example"
    bridge.token = "fixture"
    commands = [{"id": "big", "name": name}, {"id": "next", "name": "get_projects"}]
    large = {"status": "applied", "task_id": 42, "text": "x" * 100001}
    bridge.commands.execute = AsyncMock(side_effect=[large, {"status": "applied"}])
    sent = []
    done = asyncio.Event()

    async def post(url, **kwargs):
        body = kwargs["json"]
        if body["action"] == "poll":
            return Mock(json=lambda: {"commands": commands})
        sent.append(body.copy())
        if body["id"] == "next":
            done.set()
        return Mock(status_code=[413, second_status, 200][len(sent) - 1])

    client = Mock()
    client.__aenter__ = AsyncMock(return_value=SimpleNamespace(post=post))
    client.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client)
    job = asyncio.create_task(bridge.listen())
    try:
        await asyncio.wait_for(done.wait(), 2)
        assert [p["id"] for p in sent] == ["big", "big", "next"]
        assert sent[0]["result"] == large and bridge.commands.execute.await_count == 2
        if name == "get_tasks":
            assert sent[1]["result"]["status"] == "failed" and "limit" in sent[1]["result"]["error"]
        else:
            assert sent[1]["result"] == {"status": "applied", "task_id": 42}
    finally:
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)


async def test_reset_requires_local_disconnect(services, relay):
    from database import DatabaseError, db

    bridge = new_bridge()
    services.task.before_reset = bridge.stop
    task = await services.task.add_task("existing")
    await bridge.start("https://relay.example", "fixture")
    await asyncio.wait_for(relay.wait(), 2)
    remove = bridge._storage.remove
    bridge._storage.remove = AsyncMock()
    with pytest.raises(DatabaseError):
        await services.task.reset()
    assert not bridge.running and await db.load_task_by_id(task.id)
    bridge._storage.remove = remove
    await services.task.reset()
    reopened = new_bridge()
    await reopened.resume()
    assert not reopened.running and not reopened.token
    await reopened.close()
