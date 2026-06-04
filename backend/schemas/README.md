# Versioned Schema Contracts

Typed JSON Schema contracts extracted from managed subagent `output_schema` definitions.

- Current version: `v1`
- Registry: `v1/schema_registry.json`

## Purpose

- Enforce structured outputs between orchestrator stages
- Prevent schema drift between subagents and backend code
- Support validation before persistence and downstream handoffs

## Notes

Some schemas are tightened versus upstream defaults by requiring key nested fields
(e.g., valuation `portco_id/reported_fv/method`, KYC entity keys).
