import asyncio
import json
import logging
import time
import os
from pathlib import Path
import socket
import sqlite3
import ssl
from urllib.parse import urlparse

import httpx
import flet as ft
from flet_android_background import BackgroundTask
from flet_secure_storage import SecureStorage

from config import FONT_SIZE_3XL, FONT_SIZE_BASE
from database import DatabaseError
from i18n import t
from services.remote_commands import RemoteCommands


logger = logging.getLogger(__name__)


class BridgeError(ValueError):
    def __init__(self, key):
        self.key = key
        super().__init__(t(key))


def connection_notice(error):
    key = "bridge_connect_error"
    code = None
    cause = error
    seen = set()
    while cause is not None and id(cause) not in seen:
        seen.add(id(cause))
        if isinstance(cause, ssl.SSLError):
            key = "bridge_tls_error"
            break
        if isinstance(cause, socket.gaierror):
            key = "bridge_dns_error"
            break
        if isinstance(cause, (TimeoutError, httpx.TimeoutException)):
            key = "bridge_timeout_error"
            break
        if isinstance(cause, OSError) and isinstance(cause.errno, int):
            code = cause.errno
        cause = cause.__cause__ or cause.__context__
    if isinstance(error, BridgeError):
        key = error.key
    elif isinstance(error, httpx.HTTPStatusError):
        code = error.response.status_code
        key = "bridge_auth_error" if code in (401, 403) else "bridge_http_error"
    elif key == "bridge_connect_error":
        if isinstance(error, httpx.InvalidURL):
            key = "bridge_https_required"
        elif isinstance(error, httpx.RequestError):
            key = "bridge_network_error"
        elif isinstance(error, (RuntimeError, ft.FletException)):
            key = "bridge_background_error"
        elif isinstance(error, OSError):
            key = "bridge_storage_error"
    logger.warning("TrebnicBridge %s type=%s code=%s", key, type(error).__name__, code)
    if isinstance(error, httpx.HTTPStatusError):
        return f"{t(key)} (HTTP {code})"
    return t(key)


class ChatGPTBridge:
    _key = "trebnic.bridge.v1"

    def __init__(self, page, api, is_locked):
        self.page = page
        self.commands = RemoteCommands(api, is_locked)
        self.runner = BackgroundTask()
        self.path = Path(os.environ.get("FLET_APP_STORAGE_DATA") or ".") / ".chatgpt-bridge.json"
        self.status = "bridge_disconnected"
        self.url = ""
        self.token = ""
        self.enabled = False
        self._closed = False
        self._lifecycle = asyncio.Lock()
        self._desktop_task = None
        self._storage = SecureStorage()
        self._loaded = False
        self._until = 0

    async def _load(self):
        if self._loaded:
            return
        stored = await self._storage.get(self._key)
        if stored is not None or self.path.exists():
            config = json.loads(stored if stored is not None else self.path.read_text(encoding="utf-8"))
            self.url, self.token = self._credentials(config["url"], config["token"])
            self.enabled = config.get("enabled") is True
            self._until = int(config.get("until", 0))
            if stored is None:
                await self._save(self.enabled)
        self._remove_legacy()
        self._loaded = True

    def _remove_legacy(self):
        self.path.unlink(missing_ok=True)
        self.path.with_suffix(".tmp").unlink(missing_ok=True)

    @staticmethod
    def _credentials(url, token):
        if not isinstance(url, str) or not isinstance(token, str):
            raise BridgeError("bridge_https_required")
        parsed = urlparse(url.strip())
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.query or parsed.fragment:
            raise BridgeError("bridge_https_required")
        if not token.strip():
            raise BridgeError("bridge_token_required")
        return url.strip().rstrip("/"), token.strip()

    async def _save(self, enabled):
        record = json.dumps({"url": self.url, "token": self.token, "enabled": enabled, "until": self._until})
        await self._storage.set(self._key, record)
        if await self._storage.get(self._key) != record:
            raise BridgeError("bridge_storage_error")
        self._remove_legacy()
        self.enabled = enabled
        self._loaded = True

    @property
    def running(self):
        return self.runner.running or (self._desktop_task is not None and not self._desktop_task.done())

    async def _begin(self):
        if self.page.platform == ft.PagePlatform.ANDROID:
            until = time.strftime("%H:%M", time.localtime(self._until))
            if not await self.runner.start(
                self._android_session, notification_id=7301, title=t("bridge_notification_title"),
                body=t("bridge_notification_body").format(until=until),
            ):
                raise BridgeError("bridge_retrying")
        else:
            self._desktop_task = asyncio.create_task(self.listen())
        self.status = "bridge_retrying"

    async def _android_session(self):
        try:
            async with asyncio.timeout(max(0, self._until - time.time())):
                await self.listen()
        except TimeoutError:
            self.enabled = False
            self.status = "bridge_disconnected"

    async def start(self, url, token):
        url, token = self._credentials(url, token)
        async with self._lifecycle:
            if self._closed:
                return
            async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
                response = await client.post(url + "/api/device",
                    headers={"OAI-Sites-Authorization": "Bearer " + token}, json={"action": "ping"})
                response.raise_for_status()
                try:
                    service = response.json()
                except ValueError:
                    raise BridgeError("bridge_wrong_service") from None
                if not isinstance(service, dict) or service.get("service") != "trebnic-bridge":
                    raise BridgeError("bridge_wrong_service")
            if self.page.platform == ft.PagePlatform.ANDROID and not await self.runner.service.request_permissions():
                raise BridgeError("bridge_permission")
            await self._halt()
            previous = self.url, self.token, self._until
            self._until = int(time.time()) + 345 * 60
            self.url, self.token = url, token
            try:
                await self._begin()
                await self._save(True)
            except (OSError, RuntimeError, ValueError, ft.FletException, asyncio.CancelledError):
                self.url, self.token, self._until = previous
                await self._halt()
                raise

    async def resume(self):
        async with self._lifecycle:
            if self._closed or self.running:
                return
            try:
                await self._load()
            except (OSError, KeyError, TypeError, RuntimeError, ValueError, TimeoutError, ft.FletException):
                self.status = "bridge_storage_error"
                return
            if not self.enabled:
                return
            try:
                if self.page.platform == ft.PagePlatform.ANDROID:
                    allowed = getattr(self.runner.service, "resume_allowed", None)
                    if allowed is None or not await allowed(7301):
                        self.status = "bridge_disconnected"
                        return
                    if not self._until:
                        self._until = int(time.time()) + 345 * 60
                        await self._save(True)
                    if self._until <= time.time():
                        self.status = "bridge_disconnected"
                        return
                await self._begin()
            except (OSError, RuntimeError, ValueError, ft.FletException):
                self.status = "bridge_disconnected"

    @property
    def headers(self):
        return {"OAI-Sites-Authorization": "Bearer " + self.token}

    async def _halt(self):
        await self.runner.stop()
        if self._desktop_task:
            self._desktop_task.cancel()
            await asyncio.gather(self._desktop_task, return_exceptions=True)
            self._desktop_task = None
        self.status = "bridge_disconnected"

    async def stop(self):
        async with self._lifecycle:
            try:
                self._remove_legacy()
                await self._storage.remove(self._key)
                if await self._storage.get(self._key) is not None:
                    raise BridgeError("bridge_storage_error")
            finally:
                self.enabled = False
                self.token = ""
                self._loaded = True
                await self._halt()

    async def close(self):
        async with self._lifecycle:
            self._closed = True
            await self.runner.on_session_close()
            await self._halt()

    async def _send_result(self, client, command, result):
        payload = {"action": "result", "id": command["id"], "result": result}
        url = self.url + "/api/device"
        reply = await client.post(url, headers=self.headers, json=payload)
        if reply.status_code == 413:
            if command["name"].startswith("get_"):
                payload["result"] = {"status": "failed", "error": "Result too large. Narrow the query or lower the limit."}
            else:
                payload["result"] = {k: result[k] for k in ("status", "task_id") if k in result}
            reply = await client.post(url, headers=self.headers, json=payload)
            if reply.status_code == 413:
                return False
        reply.raise_for_status()
        return True

    async def listen(self):
        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
                while True:
                    try:
                        response = await client.post(self.url + "/api/device", headers=self.headers,
                                                     json={"action": "poll"})
                        response.raise_for_status()
                        retry = False
                        data = response.json()
                        commands = data.get("commands") if isinstance(data, dict) else None
                        if not isinstance(commands, list):
                            raise ValueError("Invalid poll")
                        for command in commands:
                            if (not isinstance(command, dict) or not isinstance(command.get("id"), str)
                                    or not isinstance(command.get("name"), str)
                                    or not isinstance(command.get("arguments", {}), dict)):
                                retry = True
                                continue
                            result = await self.commands.execute(command)
                            if not await self._send_result(client, command, result):
                                retry = True
                        self.status = "bridge_retrying" if retry else "bridge_connected"
                    except (httpx.HTTPError, DatabaseError, sqlite3.Error, ValueError, KeyError, TypeError):
                        self.status = "bridge_retrying"
                    await asyncio.sleep(3)
        finally:
            self.status = "bridge_disconnected"

    def show(self, event=None):
        url = ft.TextField(label=t("bridge_address"), value=self.url, keyboard_type=ft.KeyboardType.URL)
        token = ft.TextField(label=t("bridge_token"), value=self.token, password=True)
        status = ft.Text(t(self.status), size=FONT_SIZE_BASE)
        async def connect(event):
            try:
                await self.start(url.value, token.value)
                self.page.pop_dialog()
            except (httpx.HTTPError, httpx.InvalidURL, ValueError, OSError, RuntimeError, ft.FletException) as error:
                status.value = connection_notice(error)
            self.page.update()
        async def disconnect(event):
            try:
                await self.stop()
                token.value = ""
                status.value = t(self.status)
            except (OSError, ValueError, RuntimeError, ft.FletException):
                status.value = t("bridge_storage_error")
            self.page.update()
        dialog = ft.AlertDialog(title=ft.Text(t("bridge_title"), size=FONT_SIZE_3XL),
            content=ft.Column([ft.Text(t("bridge_help")), url, token, status], tight=True, width=400),
            actions=[ft.TextButton(t("bridge_disconnect"), on_click=disconnect),
                     ft.TextButton(t("bridge_connect"), on_click=connect),
                     ft.TextButton(t("close"), on_click=lambda e: self.page.pop_dialog())])
        self.page.show_dialog(dialog)
