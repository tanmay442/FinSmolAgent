from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
PROMPTS_ROOT = PROJECT_ROOT / "backend" / "prompts"

SYSTEM_PROMPTS: dict[str, Path] = {
    "earnings-reviewer": PROMPTS_ROOT / "earnings-reviewer" / "system.md",
    "market-researcher": PROMPTS_ROOT / "market-researcher" / "system.md",
    "model-builder": PROMPTS_ROOT / "model-builder" / "system.md",
    "valuation-reviewer": PROMPTS_ROOT / "valuation-reviewer" / "system.md",
    "kyc-screener": PROMPTS_ROOT / "kyc-screener" / "system.md",
}


def load_system_prompt(agent_slug: str) -> str:
    path = SYSTEM_PROMPTS[agent_slug]
    return path.read_text(encoding="utf-8")
