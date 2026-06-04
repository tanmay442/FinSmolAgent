from __future__ import annotations

import json
import re
from typing import Any

import jsonschema

from .contracts import HandoffRequest


ALLOWED_HANDOFF_TARGETS = {
    "kyc-screener",
    "market-researcher",
    "earnings-reviewer",
    "model-builder",
    "valuation-reviewer",
    "gl-reconciler",
}

HANDOFF_PAYLOAD_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["event"],
    "properties": {
        "event": {"type": "string", "maxLength": 2000},
        "context_ref": {
            "type": "string",
            "maxLength": 256,
            "pattern": r"^[A-Za-z0-9 ._/:#-]+$",
        },
    },
}

HANDOFF_RE = re.compile(r'\{"type"\s*:\s*"handoff_request".*?\}', re.DOTALL)


def extract_handoff_blob(text: str) -> dict[str, Any] | None:
    match = HANDOFF_RE.search(text)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


def validate_handoff_blob(blob: dict[str, Any]) -> HandoffRequest | None:
    target = blob.get("target_agent")
    payload = blob.get("payload")

    if target not in ALLOWED_HANDOFF_TARGETS:
        return None

    try:
        jsonschema.validate(instance=payload, schema=HANDOFF_PAYLOAD_SCHEMA)
    except jsonschema.ValidationError:
        return None

    try:
        return HandoffRequest.model_validate(blob)
    except Exception:
        return None


def extract_and_validate_handoff(text: str) -> HandoffRequest | None:
    blob = extract_handoff_blob(text)
    if not blob:
        return None
    return validate_handoff_blob(blob)
