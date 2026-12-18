import asyncio
import logging

import flet as ft
from flet_stt import FletStt, SttErrorData, SttStatus

from config import COLORS
from i18n import t

logger = logging.getLogger(__name__)


class VoiceInput:
    def __init__(self, snack):
        self.snack = snack
        self.service = FletStt(on_status=self._status, on_error=self._error)
        self.field = None
        self.button = None
        self._ready = False
        self._generation = 0
        self._stop_timer = None

    def _show_mic(self, active):
        if self.button is not None:
            self.button.icon = ft.Icons.STOP_CIRCLE if active else ft.Icons.MIC
            self.button.icon_color = COLORS["danger"] if active else COLORS["accent"]
            if self.button.parent is not None:
                self.button.update()

    def _clear(self):
        if self._stop_timer is not None:
            self._stop_timer.cancel()
            self._stop_timer = None
        self._generation += 1
        self._show_mic(False)
        self.field = self.button = None

    def _status(self, event):
        status = SttStatus(event)
        if status.done and not status.restarting:
            self._clear()

    def _error(self, event):
        if self.field is not None:
            self._clear()
            self.snack.show(f"{t('stt_error')}: {SttErrorData(event).error}", COLORS["danger"])

    async def cancel(self):
        if self.field is None:
            return
        self._clear()
        if self._ready:
            try:
                await asyncio.wait_for(self.service.cancel(), 2.5)
            except Exception as exc:
                logger.warning("Dictation cancellation: %s", type(exc).__name__)

    async def toggle(self, field: ft.TextField, button: ft.IconButton):
        if field is None or field.disabled:
            return
        generation = self._generation
        try:
            if self.field is field:
                if self._ready:
                    if self._stop_timer is not None:
                        return
                    await self.service.stop()
                    if self._generation == generation and self._stop_timer is None:
                        self._stop_timer = asyncio.get_running_loop().call_later(3.5, self._clear)
                else:
                    self._clear()
                return
            if self.field is not None:
                await self.cancel()
            self._generation += 1
            generation = self._generation
            self.field, self.button = field, button
            self._show_mic(True)
            if not self._ready:
                ready = await asyncio.wait_for(self.service.initialize(), timeout=5)
                if self._generation != generation:
                    return
                if not ready:
                    self._clear()
                    self.snack.show(t("stt_not_available"), COLORS["danger"])
                    return
                self._ready = True
            if field.parent is not None:
                await asyncio.wait_for(field.focus(), timeout=2)
                if self._generation != generation or self._stop_timer is not None:
                    return
            await self.service.dictate(field, continuous=False)
        except Exception as exc:
            if self._generation == generation:
                self._clear()
                message = t("stt_not_available") if isinstance(exc, TimeoutError) else f"{t('stt_error')}: {exc}"
                self.snack.show(message, COLORS["danger"])
