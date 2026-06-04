from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from ..orchestration.contracts import ProvenanceRecord


class SqlExecutor(Protocol):
    async def execute(self, query: str, *args: object) -> None: ...


@dataclass(slots=True)
class ProvenanceRepository:
    db: SqlExecutor

    async def insert_metric(self, record: ProvenanceRecord) -> None:
        await self.db.execute(
            """
            INSERT INTO metric_provenance (
              run_id, pipeline_step, metric_key, metric_value, unit,
              source_system, source_document, source_location, retrieved_at, confidence
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
            """,
            record.run_id,
            record.pipeline_step.value,
            record.metric_key,
            str(record.metric_value),
            record.unit,
            record.source.source_system,
            record.source.source_document,
            record.source.source_location,
            record.source.retrieved_at,
            record.source.confidence,
        )
