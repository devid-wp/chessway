"""In-process background jobs (asyncio tasks) keyed by an id.

Deliberately lightweight: no broker, no extra service. Limitations, by design:
- jobs live in the backend process; a restart interrupts them. Durable state
  (heartbeats, per-archive progress) is in the database, so interrupted work
  is detected and resumed, never lost or duplicated;
- one key runs at most once per process. Across processes, the database claim
  (see chesscom/importer.py) is what prevents two runs of the same import.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Hashable

logger = logging.getLogger(__name__)


class BackgroundJobs:
    def __init__(self, name: str) -> None:
        self._name = name
        self._tasks: dict[Hashable, asyncio.Task[None]] = {}

    def running(self, key: Hashable) -> bool:
        task = self._tasks.get(key)
        return task is not None and not task.done()

    def start(self, key: Hashable, job: Callable[[], Awaitable[None]]) -> bool:
        """Start `job` unless one with `key` is already running. True if started."""
        if self.running(key):
            return False

        async def _run() -> None:
            try:
                await job()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("%s job %s failed", self._name, key)

        task = asyncio.create_task(_run(), name=f"{self._name}:{key}")
        self._tasks[key] = task
        task.add_done_callback(lambda done: self._forget(key, done))
        return True

    def _forget(self, key: Hashable, task: asyncio.Task[None]) -> None:
        if self._tasks.get(key) is task:
            del self._tasks[key]

    async def wait(self, key: Hashable) -> None:
        """Wait for the job with `key` to finish (tests, shutdown)."""
        task = self._tasks.get(key)
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)

    async def wait_all(self) -> None:
        tasks = list(self._tasks.values())
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def cancel(self, key: Hashable) -> None:
        task = self._tasks.get(key)
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def shutdown(self) -> None:
        tasks = [task for task in self._tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
