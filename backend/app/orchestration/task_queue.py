from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(slots=True)
class QueueJob:
    job_id: str
    queue_name: str
    payload: dict[str, Any]
    created_at: datetime = field(default_factory=datetime.utcnow)


class InMemoryTaskQueue:
    """Minimal async queue scaffold.

    Replace with Redis/Celery/RQ/Temporal adapter in production.
    """

    def __init__(self) -> None:
        self._queues: dict[str, asyncio.Queue[QueueJob]] = {}

    def _q(self, queue_name: str) -> asyncio.Queue[QueueJob]:
        if queue_name not in self._queues:
            self._queues[queue_name] = asyncio.Queue()
        return self._queues[queue_name]

    async def enqueue(self, job: QueueJob) -> None:
        await self._q(job.queue_name).put(job)

    async def dequeue(self, queue_name: str) -> QueueJob:
        return await self._q(queue_name).get()
