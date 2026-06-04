# Extracted Prompt Pack

This directory contains the extracted core logic from `financial-services/` for the H1 target components.

## Included components

- `earnings-reviewer`
- `market-researcher`
- `model-builder`
- `valuation-reviewer`
- `kyc-screener`

Each component includes:

- `system.md` — canonical orchestrator system prompt
- `skills/<skill>/...` — selected skill prompts and reference files required for backend execution

## Source of truth

Files were extracted from:

- `financial-services/plugins/agent-plugins/<agent>/agents/<agent>.md`
- `financial-services/plugins/agent-plugins/<agent>/skills/*`

If you refresh upstream content, re-extract and keep schema versions in `../schemas/v1/` aligned.
