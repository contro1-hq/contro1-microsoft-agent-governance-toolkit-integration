# Architecture

Microsoft Agent Governance Toolkit and Contro1 should sit at different layers.

Microsoft AGT:
- Evaluates policy before tool execution.
- Returns allow, deny, or require approval.
- Owns local policy files, enforcement hooks, and any runtime-specific security checks.

Contro1:
- Receives approval requests when policy requires human review.
- Routes by role, department, priority, and shift.
- Captures reviewer decision comments.
- Tracks SLA, escalation, callback delivery, and audit evidence.
- Returns signed callbacks so the runtime can resume safely.

## Flow

1. Agent proposes a tool call.
2. Microsoft AGT evaluates the tool call.
3. If allowed, the tool may run and optionally log a Contro1 audit record.
4. If denied, the tool does not run.
5. If `require_approval`, the bridge creates a Contro1 request with `policy_context`.
6. Contro1 routes the request to a human reviewer.
7. The reviewer approves or denies with a required comment when configured.
8. Contro1 sends a signed webhook.
9. The runtime verifies the signature and resumes only on approved status.

Production approvals must use the Contro1 API and signed webhooks. MCP is for implementation assistance, not approval transport.
