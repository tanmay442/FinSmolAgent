from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class PiSandboxConfig:
    workspace_root: Path
    timeout_seconds: int = 180
    deterministic_seed: int = 42
    allowed_python_imports: tuple[str, ...] = (
        "pandas",
        "numpy",
        "scipy",
        "statsmodels",
        "sklearn",
        "PyPortfolioOpt",
        "cvxpy",
    )


@dataclass(slots=True)
class PiRunResult:
    return_code: int
    stdout: str
    stderr: str
    result_json_path: Path


class PiSandboxError(RuntimeError):
    pass


def _resolve_workspace(config: PiSandboxConfig, run_id: str) -> Path:
    workspace = (config.workspace_root / run_id).resolve()
    if config.workspace_root.resolve() not in workspace.parents and workspace != config.workspace_root.resolve():
        raise PiSandboxError("Workspace escape detected")
    workspace.mkdir(parents=True, exist_ok=True)
    return workspace


def _build_guardrailed_prompt(task_description: str, config: PiSandboxConfig) -> str:
    imports = ", ".join(config.allowed_python_imports)
    return (
        "You are running in a sandbox. "
        "Only use these Python imports: "
        f"{imports}. "
        "Read input from ./data.json, write metrics/results to ./results.json, "
        "and transaction/debug logs to ./transactions.log. "
        f"Task: {task_description}"
    )


async def run_pi_backtest_task(
    *,
    run_id: str,
    task_description: str,
    config: PiSandboxConfig,
) -> PiRunResult:
    workspace = _resolve_workspace(config, run_id)
    result_json_path = workspace / "results.json"

    prompt = _build_guardrailed_prompt(task_description, config)

    env = os.environ.copy()
    env["PYTHONHASHSEED"] = str(config.deterministic_seed)

    process = await asyncio.create_subprocess_exec(
        "pi",
        "-p",
        prompt,
        "--work-dir",
        str(workspace),
        "--mode",
        "json",
        cwd=str(workspace),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
    )

    try:
        stdout_b, stderr_b = await asyncio.wait_for(process.communicate(), timeout=config.timeout_seconds)
    except asyncio.TimeoutError as exc:
        process.kill()
        raise PiSandboxError(f"Pi run timed out after {config.timeout_seconds}s") from exc

    stdout = stdout_b.decode("utf-8", errors="replace")
    stderr = stderr_b.decode("utf-8", errors="replace")

    if process.returncode != 0:
        raise PiSandboxError(f"Pi process failed (code={process.returncode}): {stderr[-1000:]}")

    if not result_json_path.exists():
        raise PiSandboxError("Pi run completed without writing results.json")

    # Validate JSON readability to fail fast on malformed output.
    try:
        json.loads(result_json_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PiSandboxError("results.json is not valid JSON") from exc

    return PiRunResult(
        return_code=process.returncode,
        stdout=stdout,
        stderr=stderr,
        result_json_path=result_json_path,
    )
