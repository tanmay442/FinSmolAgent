from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from .pi_sandbox import PiSandboxConfig, PiRunResult, run_pi_backtest_task


class ManagedAgentClient(Protocol):
    async def steer(self, *, agent_slug: str, event: str, context_ref: str | None = None) -> dict[str, Any]:
        """Route an event to a managed agent and return structured output."""


class BacktestRunner(Protocol):
    async def run(self, *, run_id: str, task_description: str, config: PiSandboxConfig) -> PiRunResult:
        """Execute backtest/optimization workload and return a PiRunResult-like object."""


@dataclass(slots=True)
class OrchestrationComponents:
    agent_client: ManagedAgentClient
    pi_config: PiSandboxConfig
    backtest_runner: BacktestRunner | None = None

    async def run_kyc_screener(self, *, packet_id: str, context_ref: str) -> dict[str, Any]:
        return await self.agent_client.steer(
            agent_slug="kyc-screener",
            event=f"Screen onboarding packet {packet_id}",
            context_ref=context_ref,
        )

    async def run_market_researcher(self, *, sector_or_theme: str, angle: str, context_ref: str) -> dict[str, Any]:
        return await self.agent_client.steer(
            agent_slug="market-researcher",
            event=f"Primer: {sector_or_theme}, angle: {angle}",
            context_ref=context_ref,
        )

    async def run_earnings_reviewer(self, *, ticker: str, period: str, context_ref: str) -> dict[str, Any]:
        return await self.agent_client.steer(
            agent_slug="earnings-reviewer",
            event=f"Process earnings: {ticker} {period}",
            context_ref=context_ref,
        )

    async def run_model_builder(
        self,
        *,
        ticker: str,
        model_type: str,
        assumptions: dict[str, Any],
        context_ref: str,
    ) -> dict[str, Any]:
        return await self.agent_client.steer(
            agent_slug="model-builder",
            event=f"Build {model_type} for {ticker}, assumptions: {assumptions}",
            context_ref=context_ref,
        )

    async def run_backtest_and_optimize(self, *, run_id: str, task_description: str) -> PiRunResult:
        if self.backtest_runner is not None:
            return await self.backtest_runner.run(
                run_id=run_id,
                task_description=task_description,
                config=self.pi_config,
            )

        return await run_pi_backtest_task(
            run_id=run_id,
            task_description=task_description,
            config=self.pi_config,
        )

    async def run_valuation_reviewer(self, *, fund: str, as_of: str, context_ref: str) -> dict[str, Any]:
        return await self.agent_client.steer(
            agent_slug="valuation-reviewer",
            event=f"Review portco valuations for fund {fund} as of {as_of}",
            context_ref=context_ref,
        )
