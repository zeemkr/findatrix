"""Space request starts across clients in one Python session."""

import asyncio
from threading import Lock
from time import monotonic


class RequestPacer:
    def __init__(self):
        self._lock = Lock()
        self._last_request = float("-inf")
        self._last_interval = 0.0

    async def wait(self, interval):
        while True:
            with self._lock:
                now = monotonic()
                delay = self._last_request + max(self._last_interval, interval) - now
                if delay <= 0:
                    self._last_request, self._last_interval = now, interval
                    return
            await asyncio.sleep(delay)
