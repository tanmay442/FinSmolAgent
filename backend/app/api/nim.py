from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Any

import httpx

from ..orchestration.components import ManagedAgentClient


logger = logging.getLogger("uvicorn.error")


class NimConfigError(RuntimeError):
    """Raised when NVIDIA NIM configuration is missing or invalid."""


class NimAPIError(RuntimeError):
    """Raised when a NIM API call fails or returns unreadable output."""


_AGENT_SYSTEM_PROMPTS: dict[str, str] = {
    "kyc-screener": (
        "You are a KYC screening agent. Analyze the provided onboarding packet "
        "and return a JSON object with keys: disposition (string), risk_score (number), notes (string)."
    ),
    "market-researcher": (
        "You are a market research agent. Given a sector/theme and angle, "
        "return a JSON summary with keys: summary (string), key_drivers (list of strings), sentiment (string)."
    ),
    "earnings-reviewer": (
        "You are an earnings review agent. Given a ticker and period, "
        "return a JSON object with keys: revenue_growth (number), eps_beat (boolean), guidance (string)."
    ),
    "model-builder": (
        "You are a financial model builder agent. Given a ticker, model type and assumptions, "
        "return a JSON object with keys: model_summary (string), key_assumptions (dict), output_metrics (dict)."
    ),
    "valuation-reviewer": (
        "You are a valuation review agent. Given a fund and as-of date, "
        "return a JSON object with keys: valuation_summary (string), adjustments (list of strings), status (string)."
    ),
}


def _default_system_prompt(agent_slug: str) -> str:
    return _AGENT_SYSTEM_PROMPTS.get(
        agent_slug,
        "You are a helpful assistant. Return your answer as a JSON object."
    )


def _parse_timeout_seconds(raw: str | None, *, default: float) -> float:
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise NimConfigError(f"Invalid NIM_TIMEOUT_SECONDS={raw!r}; expected a number") from exc
    if value <= 0:
        raise NimConfigError("NIM_TIMEOUT_SECONDS must be > 0")
    return value


@dataclass(slots=True)
class NimManagedAgentConfig:
    api_base_url: str
    api_key: str
    model: str
    timeout_seconds: float
    max_tokens: int
    temperature: float
    chat_completions_path: str

    @classmethod
    def from_env(cls) -> NimManagedAgentConfig:
        api_key = os.getenv("NIM_API_KEY", "").strip() or os.getenv("NVIDIA_API_KEY", "").strip()
        if not api_key:
            raise NimConfigError(
                "NIM_API_KEY (or NVIDIA_API_KEY) is required when FSI_AGENT_MODE=managed"
            )

        api_base_url = os.getenv("NIM_BASE_URL", "https://integrate.api.nvidia.com").strip().rstrip("/")
        if not api_base_url:
            raise NimConfigError("NIM_BASE_URL cannot be empty")

        model = os.getenv("NIM_MODEL", "meta/llama-3.1-8b-instruct").strip()
        if not model:
            raise NimConfigError("NIM_MODEL cannot be empty")

        chat_completions_path = os.getenv("NIM_CHAT_COMPLETIONS_PATH", "/v1/chat/completions").strip()
        if not chat_completions_path:
            raise NimConfigError("NIM_CHAT_COMPLETIONS_PATH cannot be empty")

        try:
            max_tokens = int(os.getenv("NIM_MAX_TOKENS", "1024").strip() or "1024")
        except ValueError as exc:
            raise NimConfigError(f"Invalid NIM_MAX_TOKENS: {exc}") from exc

        try:
            temperature = float(os.getenv("NIM_TEMPERATURE", "0.2").strip() or "0.2")
        except ValueError as exc:
            raise NimConfigError(f"Invalid NIM_TEMPERATURE: {exc}") from exc

        return cls(
            api_base_url=api_base_url,
            api_key=api_key,
            model=model,
            timeout_seconds=_parse_timeout_seconds(os.getenv("NIM_TIMEOUT_SECONDS"), default=120.0),
            max_tokens=max_tokens,
            temperature=temperature,
            chat_completions_path=chat_completions_path,
        )


class NimManagedAgentClient(ManagedAgentClient):
    """Managed-agent adapter backed by NVIDIA NIM OpenAI-compatible chat completions."""

    def __init__(
        self,
        config: NimManagedAgentConfig,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config

        headers = {
            "Authorization": f"Bearer {config.api_key}",
            "Content-Type": "application/json",
        }

        self._client = http_client or httpx.AsyncClient(
            base_url=config.api_base_url,
            headers=headers,
            timeout=config.timeout_seconds,
        )
        self._owns_client = http_client is None

    @classmethod
    def from_env(cls) -> NimManagedAgentClient:
        return cls(NimManagedAgentConfig.from_env())

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def steer(self, *, agent_slug: str, event: str, context_ref: str | None = None) -> dict[str, Any]:
        system_prompt = _default_system_prompt(agent_slug)
        user_content = event
        if context_ref:
            user_content = f"[Context: {context_ref}]\n{event}"

        payload = {
            "model": self._config.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            "temperature": self._config.temperature,
            "max_tokens": self._config.max_tokens,
        }

        endpoint = self._config.chat_completions_path
        logger.info("NIM_AGENT_CALL agent=%s endpoint=%s model=%s", agent_slug, endpoint, self._config.model)

        try:
            response = await self._client.post(endpoint, json=payload)
        except httpx.HTTPError as exc:
            raise NimAPIError(f"NIM call failed for {agent_slug}: {exc}") from exc

        if response.status_code >= 400:
            raise NimAPIError(
                f"NIM call failed (agent={agent_slug}, status={response.status_code}, "
                f"body={_truncate(response.text)})"
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise NimAPIError(
                f"NIM response for {agent_slug} was not valid JSON: {_truncate(response.text)}"
            ) from exc

        output = _extract_output_dict(body)
        if output is None:
            top_level_keys = sorted(body.keys()) if isinstance(body, dict) else []
            raise NimAPIError(
                f"NIM response did not contain a parseable output payload "
                f"(agent={agent_slug}, keys={top_level_keys})"
            )

        logger.info(
            "NIM_AGENT_CALL_OK agent=%s endpoint=%s output_keys=%s",
            agent_slug,
            endpoint,
            sorted(output.keys()),
        )

        return output


def _extract_output_dict(payload: Any) -> dict[str, Any] | None:
    if isinstance(payload, dict):
        for key in ("output", "result", "agent_output", "payload", "data", "json"):
            if key in payload:
                candidate = _extract_output_dict(payload[key])
                if candidate is not None:
                    return candidate

        choices = payload.get("choices")
        if isinstance(choices, list) and choices:
            return _extract_output_dict(choices[0])

        message = payload.get("message")
        if isinstance(message, dict):
            return _extract_output_dict(message)

        content = payload.get("content")
        if isinstance(content, str):
            return _extract_output_dict(content)

        for key in ("text", "message", "response"):
            if key in payload:
                value = payload[key]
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
        "id", "type", "object", "status", "model", "usage", "created_at", "updated_at",
        "stop_reason", "events", "content", "error", "text", "message", "response", "json",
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
