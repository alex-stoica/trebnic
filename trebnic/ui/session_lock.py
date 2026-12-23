import asyncio

from config import AUTO_LOCK_TIMEOUT, BACKGROUND_LOCK_TIMEOUT
from services.elapsed import seconds


class SessionLock:
    def __init__(self, lock):
        self.lock = lock
        self.background = None
        self.timer = None
        self.activity()

    def cancel(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None

    def _schedule(self):
        self.cancel()
        deadlines = []
        if AUTO_LOCK_TIMEOUT:
            deadlines.append(self.last_input + AUTO_LOCK_TIMEOUT)
        if self.background is not None and BACKGROUND_LOCK_TIMEOUT:
            deadlines.append(self.background + BACKGROUND_LOCK_TIMEOUT)
        if deadlines:
            self.deadline = min(deadlines)
            loop = asyncio.get_running_loop()
            self.timer = loop.call_later(max(0, self.deadline - seconds()), self._expire)

    def _expire(self):
        self.cancel()
        asyncio.create_task(self.lock())

    def activity(self):
        self.last_input = seconds()
        self._schedule()

    def suspend(self):
        if self.background is None:
            self.background = seconds()
            self._schedule()

    async def resume(self):
        expired = self.timer is not None and seconds() >= self.deadline
        self.background = None
        self.cancel()
        if expired:
            await self.lock()
        self.activity()
