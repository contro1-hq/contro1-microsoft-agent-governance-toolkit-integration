---
name: contro1-microsoft-agent-governance-toolkit-integration
description: Inspect Microsoft Agent Governance Toolkit policy decisions, map require_approval outcomes to Contro1 requests, add signed webhook handling, and verify fail-closed behavior.
user_invocable: true
---

# Contro1 Microsoft AGT Integration Skill

Use this skill when a customer uses Microsoft Agent Governance Toolkit and wants human approvals handled by Contro1.

Core message:

**Policy engines decide when approval is required. Contro1 runs the approval path.**

## Boundaries

- Microsoft AGT owns policy enforcement.
- Contro1 owns human approval routing, SLA/escalation, signed callbacks, and evidence.
- `policy_context` is evidence metadata, not local policy enforcement.
- MCP can help inspect and implement code, but production approvals must go through signed Contro1 APIs and webhooks.

## Workflow

1. Inspect the repo and locate Microsoft AGT policy evaluation points.
2. Identify where policy returns `require_approval`.
3. Map each approval decision to a Contro1 request.
4. Preserve policy evidence in `policy_context`.
5. Use deterministic `external_request_id` or `Idempotency-Key`.
6. Add signed webhook verification.
7. Resume only on `status: "approved"`.
8. Fail closed on `denied`, `cancelled`, `timed_out`, invalid signatures, stale timestamps, or duplicate callback delivery.
9. Add audit-only records for allowed autonomous actions that still need evidence.
10. Verify with one high-risk sandbox action end to end.

## Required Contro1 Request Fields

Send these fields when Microsoft AGT requires approval:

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

## Webhook Requirements

The callback handler must:

- Verify `X-CentCom-Signature`.
- Verify `X-CentCom-Timestamp` and reject stale callbacks.
- Deduplicate `X-CentCom-Request-Id`.
- Resume only on `approved`.
- Fail closed on every other status.
- Log callback results for local observability.

## References

- Repo: `https://github.com/contro1-hq/contro1-microsoft-agent-governance-toolkit-integration`
- Architecture: `https://github.com/contro1-hq/contro1-microsoft-agent-governance-toolkit-integration/blob/main/docs/architecture.md`
- Policy context mapping: `https://github.com/contro1-hq/contro1-microsoft-agent-governance-toolkit-integration/blob/main/docs/policy-context-mapping.md`
- Contro1 docs: `https://contro1.com/docs/microsoft-agent-governance-toolkit-integration`
- Requests API: `https://contro1.com/docs/requests-api`
- Webhooks: `https://contro1.com/docs/webhooks`
