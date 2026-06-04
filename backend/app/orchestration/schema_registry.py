from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_REGISTRY_PATH = PROJECT_ROOT / "backend" / "schemas" / "v1" / "schema_registry.json"


class SchemaValidationError(ValueError):
    pass


def _load_registry() -> dict[str, Any]:
    return json.loads(SCHEMA_REGISTRY_PATH.read_text(encoding="utf-8"))


def load_schema(schema_name: str) -> dict[str, Any]:
    registry = _load_registry()
    schema_path = PROJECT_ROOT / registry["schemas"][schema_name]
    return json.loads(schema_path.read_text(encoding="utf-8"))


def validate_payload(schema_name: str, payload: dict[str, Any]) -> None:
    schema = load_schema(schema_name)
    try:
        jsonschema.validate(instance=payload, schema=schema)
    except jsonschema.ValidationError as exc:
        raise SchemaValidationError(f"{schema_name} validation failed: {exc.message}") from exc
