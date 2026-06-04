from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from ..orchestration.components import ManagedAgentClient
from ..orchestration.pi_sandbox import PiRunResult, PiSandboxConfig


logger = logging.getLogger("uvicorn.error")


class MockManagedAgentClient(ManagedAgentClient):
    """Deterministic local stub for orchestration development.

    Replace with a real Anthropic managed-agent client adapter in production.
    """

    async def steer(self, *, agent_slug: str, event: str, context_ref: str | None = None) -> dict[str, Any]:
        logger.info(
            "MOCK_AGENT_CALL agent=%s context_ref=%s event=%s",
            agent_slug,
            context_ref,
            event,
        )
        event_upper = event.upper()

        if agent_slug == "kyc-screener":
            blocked = any(token in event_upper for token in ("EDD", "ESCALATE", "REVIEW", "HIGH-RISK"))
            if blocked:
                return {
                    "risk_rating": "high",
                    "disposition": "escalate-EDD",
                    "missing_documents": ["Proof of beneficial ownership"],
                    "escalation_reasons": ["Potential PEP match requiring enhanced due diligence"],
                    "rule_outcomes": [
                        {
                            "rule_id": "KYC-PEP-002",
                            "outcome": "fail",
                            "evidence": "Potential screening hit with confidence > 0.8",
                        }
                    ],
                }
            return {
                "risk_rating": "medium",
                "disposition": "clear",
                "missing_documents": [],
                "escalation_reasons": [],
                "rule_outcomes": [
                    {"rule_id": "KYC-DOC-001", "outcome": "pass", "evidence": "Required docs present"}
                ],
            }

        if agent_slug == "market-researcher":
            return {
                "status": "drafted",
                "artifact": "./out/primer-sector.docx",
                "summary": "Sector map, comps spread, and shortlist generated",
            }

        if agent_slug == "earnings-reviewer":
            return {
                "status": "drafted",
                "variance_table": {
                    "revenue": {"actual": 100.0, "consensus": 95.0},
                    "eps": {"actual": 2.2, "consensus": 2.0},
                },
                "note_path": "./out/note-ticker.docx",
            }

        if agent_slug == "model-builder":
            return {
                "status": "built",
                "model_path": "./out/model.xlsx",
                "model_type": "dcf",
            }

        if agent_slug == "valuation-reviewer":
            return {
                "status": "staged",
                "lp_pack_path": "./out/lp-pack-fund.xlsx",
                "flags": [],
            }

        return {
            "status": "ok",
            "agent_slug": agent_slug,
            "event": event,
            "context_ref": context_ref,
        }


class MockBacktestRunner:
    """Writes a deterministic mock results.json so API flows run without Pi installed."""

    async def run(self, *, run_id: str, task_description: str, config: PiSandboxConfig) -> PiRunResult:
        logger.info("MOCK_BACKTEST_CALL run_id=%s task=%s", run_id, task_description)

        workspace = (config.workspace_root / run_id).resolve()
        workspace.mkdir(parents=True, exist_ok=True)

        seed_digest = hashlib.sha256(run_id.encode("utf-8")).hexdigest()
        sharpe = round((int(seed_digest[:4], 16) % 250) / 100, 2)
        max_dd = round(-((int(seed_digest[4:8], 16) % 200) / 1000), 3)
        ann_return = round((int(seed_digest[8:12], 16) % 350) / 1000, 3)

        result_json_path = workspace / "results.json"
        result_json_path.write_text(
            json.dumps(
                {
                    "task": task_description,
                    "metrics": {
                        "sharpe": sharpe,
                        "max_drawdown": max_dd,
                        "annual_return": ann_return,
                    },
                    "chart_series": [
                        {"date": "2026-01-01", "strategy": 100.0, "benchmark": 100.0},
                        {"date": "2026-01-02", "strategy": 101.2, "benchmark": 100.6},
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        return PiRunResult(
            return_code=0,
            stdout="mock backtest complete",
            stderr="",
            result_json_path=Path(result_json_path),
        )
