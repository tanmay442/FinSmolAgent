from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Any

import httpx

from ..orchestration.components import ManagedAgentClient


logger = logging.getLogger("uvicorn.error")

_REQUIRED_AGENT_SLUGS: tuple[str, ...] = (
    "kyc-screener",
    "market-researcher",
    "earnings-reviewer",
    "model-builder",
    "valuation-reviewer",
)


class ManagedAgentConfigError(RuntimeError):
    """Raised when managed-agent runtime configuration is missing or invalid."""


class ManagedAgentAPIError(RuntimeError):
    """Raised when a managed-agent API call fails or returns unreadable output."""


def _agent_id_env_var(agent_slug: str) -> str:
    return f"FSI_MANAGED_AGENT_ID_{agent_slug.upper().replace('-', '_')}"


def _parse_timeout_seconds(raw: str | None, *, default: float) -> float:
    if raw is None or not raw.strip():
        return default

    try:
        value = float(raw)
    except ValueError as exc:
        raise ManagedAgentConfigError(f"Invalid FSI_MANAGED_TIMEOUT_SECONDS={raw!r}; expected a number") from exc

    if value <= 0:
        raise ManagedAgentConfigError("FSI_MANAGED_TIMEOUT_SECONDS must be > 0")

    return value


def _load_agent_ids_from_env() -> dict[str, str]:
    mapping: dict[str, str] = {}

    raw_json = os.getenv("FSI_MANAGED_AGENT_IDS_JSON")
    if raw_json and raw_json.strip():
        try:
            parsed = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise ManagedAgentConfigError("FSI_MANAGED_AGENT_IDS_JSON must be valid JSON") from exc

        if not isinstance(parsed, dict):
            raise ManagedAgentConfigError("FSI_MANAGED_AGENT_IDS_JSON must be a JSON object")

        for key, value in parsed.items():
            if not isinstance(key, str) or not isinstance(value, str):
                raise ManagedAgentConfigError(
                    "FSI_MANAGED_AGENT_IDS_JSON keys and values must all be strings"
                )

            slug = key.strip()
            agent_id = value.strip()
            if slug and agent_id:
                mapping[slug] = agent_id

    for slug in _REQUIRED_AGENT_SLUGS:
        env_name = _agent_id_env_var(slug)
        value = os.getenv(env_name)
        if value and value.strip():
            mapping[slug] = value.strip()

    return mapping


@dataclass(slots=True)
class AnthropicManagedAgentConfig:
    api_base_url: str
    api_key: str
    anthropic_version: str
    anthropic_beta: str | None
    steer_path_template: str
    event_field: str
    context_ref_field: str
    timeout_seconds: float
    agent_ids: dict[str, str]

    @classmethod
    def from_env(cls) -> AnthropicManagedAgentConfig:
        api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
        if not api_key:
            raise ManagedAgentConfigError("ANTHROPIC_API_KEY is required when FSI_AGENT_MODE=managed")

        api_base_url = os.getenv("FSI_MANAGED_API_BASE_URL", "https://api.anthropic.com").strip().rstrip("/")
        if not api_base_url:
            raise ManagedAgentConfigError("FSI_MANAGED_API_BASE_URL cannot be empty")

        steer_path_template = os.getenv(
            "FSI_MANAGED_STEER_PATH_TEMPLATE",
            "/v1/agents/{agent_id}/steer",
        ).strip()
        if not steer_path_template:
            raise ManagedAgentConfigError("FSI_MANAGED_STEER_PATH_TEMPLATE cannot be empty")

        if "{agent_id}" not in steer_path_template and "{agent_slug}" not in steer_path_template:
            raise ManagedAgentConfigError(
                "FSI_MANAGED_STEER_PATH_TEMPLATE must include {agent_id} and/or {agent_slug}"
            )

        agent_ids = _load_agent_ids_from_env()
        if "{agent_id}" in steer_path_template:
            missing = [slug for slug in _REQUIRED_AGENT_SLUGS if slug not in agent_ids]
            if missing:
                missing_env = ", ".join(_agent_id_env_var(slug) for slug in missing)
                raise ManagedAgentConfigError(
                    "Missing managed agent IDs for required slugs "
                    f"{missing}. Set FSI_MANAGED_AGENT_IDS_JSON or env vars: {missing_env}"
                )

        event_field = os.getenv("FSI_MANAGED_EVENT_FIELD", "event").strip() or "event"
        context_ref_field = os.getenv("FSI_MANAGED_CONTEXT_REF_FIELD", "context_ref").strip() or "context_ref"

        return cls(
            api_base_url=api_base_url,
            api_key=api_key,
            anthropic_version=os.getenv("FSI_MANAGED_ANTHROPIC_VERSION", "2023-06-01").strip() or "2023-06-01",
            anthropic_beta=(os.getenv("FSI_MANAGED_ANTHROPIC_BETA") or "").strip() or None,
            steer_path_template=steer_path_template,
            event_field=event_field,
            context_ref_field=context_ref_field,
            timeout_seconds=_parse_timeout_seconds(os.getenv("FSI_MANAGED_TIMEOUT_SECONDS"), default=120.0),
            agent_ids=agent_ids,
        )


class AnthropicManagedAgentClient(ManagedAgentClient):
    """Managed-agent adapter backed by Anthropic's HTTP API."""

    def __init__(
        self,
        config: AnthropicManagedAgentConfig,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config

        headers = {
            "x-api-key": config.api_key,
            "anthropic-version": config.anthropic_version,
            "content-type": "application/json",
        }
        if config.anthropic_beta:
            headers["anthropic-beta"] = config.anthropic_beta

        self._client = http_client or httpx.AsyncClient(
            base_url=config.api_base_url,
            headers=headers,
            timeout=config.timeout_seconds,
        )
        self._owns_client = http_client is None

    @classmethod
    def from_env(cls) -> AnthropicManagedAgentClient:
        return cls(AnthropicManagedAgentConfig.from_env())

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def steer(self, *, agent_slug: str, event: str, context_ref: str | None = None) -> dict[str, Any]:
        endpoint = self._build_steer_endpoint(agent_slug)

        payload: dict[str, Any] = {self._config.event_field: event}
        if context_ref:
            payload[self._config.context_ref_field] = context_ref

        logger.info(
            "MANAGED_AGENT_CALL agent=%s endpoint=%s context_ref=%s",
            agent_slug,
            endpoint,
            context_ref,
        )

        try:
            response = await self._client.post(endpoint, json=payload)
        except httpx.HTTPError as exc:
            raise ManagedAgentAPIError(f"Managed agent call failed for {agent_slug}: {exc}") from exc

        if response.status_code >= 400:
            raise ManagedAgentAPIError(
                "Managed agent call failed "
                f"(agent={agent_slug}, status={response.status_code}, body={_truncate(response.text)})"
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise ManagedAgentAPIError(
                f"Managed agent response for {agent_slug} was not valid JSON: {_truncate(response.text)}"
            ) from exc

        output = _extract_output_dict(body)
        if output is None:
            top_level_keys = sorted(body.keys()) if isinstance(body, dict) else []
            raise ManagedAgentAPIError(
                "Managed agent response did not contain a parseable output payload "
                f"(agent={agent_slug}, keys={top_level_keys})"
            )

        logger.info(
            "MANAGED_AGENT_CALL_OK agent=%s endpoint=%s output_keys=%s",
            agent_slug,
            endpoint,
            sorted(output.keys()),
        )

        return output

    def _build_steer_endpoint(self, agent_slug: str) -> str:
        agent_id = self._config.agent_ids.get(agent_slug, agent_slug)

        try:
            return self._config.steer_path_template.format(
                agent_id=agent_id,
                agent_slug=agent_slug,
            )
        except Exception as exc:
            raise ManagedAgentConfigError(
                "Failed to render FSI_MANAGED_STEER_PATH_TEMPLATE with "
                f"agent_slug={agent_slug!r}, agent_id={agent_id!r}"
            ) from exc


def _extract_output_dict(payload: Any) -> dict[str, Any] | None:
    if isinstance(payload, dict):
        # Common wrapper keys in API responses.
        for key in ("output", "result", "agent_output", "payload", "data", "json"):
            if key in payload:
                candidate = _extract_output_dict(payload[key])
                if candidate is not None:
                    return candidate

        events = payload.get("events")
        if isinstance(events, list):
            for item in reversed(events):
                candidate = _extract_output_dict(item)
                if candidate is not None:
                    return candidate

        content = payload.get("content")
        if content is not None:
            candidate = _extract_output_dict(content)
            if candidate is not None:
                return candidate

        for key in ("text", "message", "response"):
            value = payload.get(key)
            if isinstance(value, str):
                candidate = _parse_json_dict(value)
                if candidate is not None:
                    return candidate

        if _looks_like_output_payload(payload):
            return payload

        return None

    if isinstance(payload, list):
        for item in reversed(payload):
            candidate = _extract_output_dict(item)
            if candidate is not None:
                return candidate
        return None

    if isinstance(payload, str):
        return _parse_json_dict(payload)

    return None


def _looks_like_output_payload(payload: dict[str, Any]) -> bool:
    if not payload:
        return False

    non_payload_keys = {
        "id",
        "type",
        "object",
        "status",
        "model",
        "usage",
        "created_at",
        "updated_at",
        "stop_reason",
        "events",
        "content",
        "error",
        "text",
        "message",
        "response",
        "json",
    }

    return any(key not in non_payload_keys for key in payload)


def _parse_json_dict(text: str) -> dict[str, Any] | None:
    candidate = _strip_markdown_fence(text)

    try:
        parsed = json.loads(candidate)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    first_object = _extract_first_json_object(candidate)
    if not first_object:
        return None

    try:
        parsed = json.loads(first_object)
    except json.JSONDecodeError:
        return None

    return parsed if isinstance(parsed, dict) else None


def _strip_markdown_fence(text: str) -> str:
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped

    lines = stripped.splitlines()
    if len(lines) >= 2 and lines[-1].strip() == "```":
        return "\n".join(lines[1:-1]).strip()

    return stripped


def _extract_first_json_object(text: str) -> str | None:
    start: int | None = None
    depth = 0
    in_string = False
    escaped = False

    for idx, char in enumerate(text):
        if start is None:
            if char == "{":
                start = idx
                depth = 1
            continue

        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
            continue

        if char == "{":
            depth += 1
            continue

        if char == "}":
            depth -= 1
            if depth == 0 and start is not None:
                return text[start : idx + 1]

    return None


def _truncate(value: str, *, limit: int = 500) -> str:
    flattened = " ".join(value.strip().split())
    if len(flattened) <= limit:
        return flattened
    return f"{flattened[:limit]}..."
