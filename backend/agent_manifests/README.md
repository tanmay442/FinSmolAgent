# Extracted Managed-Agent Manifests

This directory mirrors selected managed-agent cookbooks from:
`financial-services/managed-agent-cookbooks/`

Included:

- earnings-reviewer
- market-researcher
- model-builder
- valuation-reviewer
- kyc-screener

Use these as deployment templates for `/v1/agents` or as reference manifests for your own orchestrator.

## Security pattern preserved

Each extracted cookbook keeps the three-tier trust boundary pattern:

1. Untrusted-doc reader (Read/Grep only)
2. Orchestrator / trusted connectors (read-only MCP)
3. Single write-holder leaf worker (Write/Edit only)
