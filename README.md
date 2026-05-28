# Contro1 Microsoft Agent Governance Toolkit Integration

Use Microsoft Agent Governance Toolkit for policy enforcement, then route every `require_approval` decision into Contro1 for a managed human decision workflow.

> Policy engines decide when approval is required. Contro1 runs the approval path.

## What this bridge does

- Microsoft AGT evaluates policy before a tool/action runs.
- If the policy result requires approval, the bridge creates a Contro1 request.
- Contro1 routes the request to the right reviewer, enforces comment rules, tracks SLA/escalation, records evidence, and returns a signed callback.
- Your runtime verifies the callback signature before resuming the protected action.

MCP can help inspect and implement integration code, but production approvals must go through signed Contro1 APIs and webhooks.

## Files

- `examples/python/microsoft_agt_contro1_bridge.py` - Python bridge example.
- `examples/typescript/microsoft-agt-contro1-bridge.ts` - TypeScript bridge example.
- `examples/python/webhook_receiver.py` - signed webhook verification and fail-closed handling.
- `examples/typescript/webhook-receiver.ts` - TypeScript signed webhook verification.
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

## Production checklist

- Send deterministic `external_request_id` or `Idempotency-Key`.
- Verify `X-CentCom-Signature` and `X-CentCom-Timestamp`.
- Reject stale callbacks and duplicate delivery IDs.
- Resume only on `status: "approved"`.
- Fail closed on `denied`, `cancelled`, `timed_out`, invalid signature, or missing request correlation.
