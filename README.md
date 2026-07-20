# Contro1 Microsoft Agent Governance Toolkit Integration

Use Microsoft Agent Governance Toolkit for policy enforcement, then route every `require_approval` decision into Contro1 for a managed human decision workflow.

> Policy engines decide when approval is required. Contro1 runs the approval path.

## What this bridge does

- Microsoft AGT evaluates policy before a tool/action runs.
- If the policy result requires approval, the bridge creates a Contro1 request.
- Contro1 routes the request to the right reviewer, enforces comment rules, tracks SLA/escalation, records evidence, and returns a signed callback.
- Your runtime verifies the callback signature before resuming the protected action.

Production approvals must go through signed Contro1 APIs and webhooks.

## Files

- `examples/python/microsoft_agt_contro1_bridge.py` - Python bridge example.
- `examples/typescript/microsoft-agt-contro1-bridge.ts` - TypeScript bridge example.
- `examples/python/webhook_receiver.py` - signed webhook verification and fail-closed handling.
- `examples/typescript/webhook-receiver.ts` - TypeScript signed webhook verification.
- `examples/python/agt_bridge_full.py` - full-capability interceptor example: every verdict, identity bridge, trust-aware quorum, provenance/traces, and the soft-forbid ask path.
- `examples/python/inventory_sync.py` - builds an `ai-registry` `inventory.json` from an AgentMesh agent export.
- `examples/policy/production-policy.yaml` - example policy metadata mapped into Contro1.
- `docs/architecture.md` - integration architecture.
- `docs/policy-context-mapping.md` - field mapping reference.
- `skills/contro1-microsoft-agent-governance-toolkit-integration.md` - coding-agent skill for implementing the bridge.

## Coding-agent skill

Copy this skill link into your code agent to inspect both your Microsoft AGT setup and the Contro1 API integration path:

```text
https://raw.githubusercontent.com/contro1-hq/contro1-microsoft-agent-governance-toolkit-integration/main/skills/contro1-microsoft-agent-governance-toolkit-integration.md
```

The skill instructs the agent to read the official Microsoft AGT repo, inspect your local AGT policy evaluation points, add a thin Contro1 bridge for `require_approval`, and implement signed webhook resume handling that fails closed.

## Environment

Copy `.env.example` and set:

```bash
CONTRO1_API_KEY=cc_live_your_key
CONTRO1_BASE_URL=https://api.contro1.com/api/centcom/v1
CONTRO1_WEBHOOK_URL=https://your-app.example.com/webhooks/contro1
CONTRO1_WEBHOOK_SECRET=whsec_your_signing_secret
```

## Minimal request shape

```json
{
  "title": "Approve governed tool call: send_email",
  "request_type": "approval",
  "source": {
    "integration": "microsoft-agent-governance-toolkit",
    "framework": "microsoft-agt",
    "workflow_id": "customer-outreach",
    "run_id": "run_123"
  },
  "context": {
    "tool_name": "send_email",
    "action_type": "external_send",
    "resource": "customer:c_8821",
    "environment": "production",
    "summary": "Send account update email to customer c_8821"
  },
  "continuation": {
    "mode": "decision",
    "webhook_url": "https://your-app.example.com/webhooks/contro1"
  },
  "risk_level": "high",
  "policy_trigger": "Outbound customer email requires human approval",
  "policy_context": {
    "source": "microsoft_agt",
    "policy_name": "production-policy",
    "rule_id": "require-approval-for-send-email",
    "rule_reason": "Outbound customer email requires human approval",
    "policy_version": "2026-05-28",
    "enforcement": "require_approval"
  },
  "approval_comment_required": true,
  "external_request_id": "agt:run_123:send_email",
  "correlation_id": "case_customer_outreach_123"
}
```

Keep provenance separate inside `context`: the tool input captured directly from the AGT-evaluated call is a `machine_observed` fact, while any free-text reason the agent itself supplied belongs in an `agent_reported` block. `agent_reported` text must never change `risk_level`, routing, or the AGT policy decision - it only informs the human reviewer. See https://contro1.com/docs/requests-api.

## Bridge capabilities

The full-capability example (`examples/python/agt_bridge_full.py`) wires up six things on top of the minimal bridge above. Details: https://contro1.com/docs/microsoft-agent-governance-toolkit-integration.

1. **Full verdict coverage** - every AGT verdict produces a Contro1 record: `permit` logs an audit record with action `agt.tool_permitted` and outcome `success`; `forbid` logs `agt.tool_forbidden` with outcome `blocked` and severity `warning`; `require_approval` uses the existing approval-request flow. All three share one `correlation_id` per run.
2. **Identity bridge** - the AGT agent DID (`did:mesh:...`) becomes `actor.agent_id` on every record and request, and the AGT trust score is synced onto every record via `machine_observed` and source metadata.
3. **Trust-aware quorum** - a helper maps the AGT trust score onto `approval_policy`: below 400, threshold approval with 2 approvals, a required security role, and separation of duties; below 700, a single approver; at or above 700, an audit-only path with no human gate.
4. **Auto provenance + traces** - the interceptor fills `context.machine_observed` (`agent_did`, `trust_score`, `verdict_chain`, `tool_input`) and keeps `agent_reported` separate, and emits one `trace_id` plus a `tool_calls[]` entry per run.
5. **Soft-forbid ask path** - a forbid tagged with policy metadata `ask_human: true` becomes a free-text request (`request_type: "input"`, or the CLI's `contro1 ask ... --wait`) instead of a hard stop; the agent resumes with the operator's response text as input. A forbid without that flag always stays a hard stop.
6. **Ops** - see `docs/policy-context-mapping.md` for the verdict-to-record mapping table, and `examples/python/inventory_sync.py` to turn an AgentMesh agent export into an `ai-registry` `inventory.json` (trust tier maps to `risk_category`). Before deploying require-approval policies, run `contro1 requests control-map --file req.json --format json` in CI to confirm the required roles/quorum are satisfiable, and export signed per-agent evidence with `contro1 evidence get <request_id>` (single request) or `GET /v1/agents/:id/evidence?format=csv` (per agent, CSV).

## Production checklist

- Send deterministic `external_request_id` or `Idempotency-Key`.
- Verify `X-CentCom-Signature` and `X-CentCom-Timestamp`.
- Reject stale callbacks and duplicate delivery IDs.
- Resume only on `status: "approved"`.
- Fail closed on `denied`, `cancelled`, `timed_out`, invalid signature, or missing request correlation.
