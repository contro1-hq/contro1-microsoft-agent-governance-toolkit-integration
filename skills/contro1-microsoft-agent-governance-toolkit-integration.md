---
name: contro1-microsoft-agent-governance-toolkit-integration
description: Implement a production bridge between Microsoft Agent Governance Toolkit and Contro1. Use when a code agent must inspect an app using Microsoft AGT policies, map AGT require_approval decisions into Contro1 human approval requests, add signed Contro1 webhook resume handling, preserve policy_context evidence, and verify fail-closed behavior.
---

# Contro1 Microsoft AGT Integration

Use this skill to connect Microsoft Agent Governance Toolkit and Contro1 in one production approval path.

Core positioning:

**Policy engines decide when approval is required. Contro1 runs the approval path.**

Security boundary:

**Production approvals must go through signed Contro1 APIs and webhooks.**

## Required References

Before editing customer code, inspect the relevant current docs and examples:

- Microsoft AGT official repo: `https://github.com/microsoft/agent-governance-toolkit`
- Contro1 AGT integration guide: `https://contro1.com/docs/microsoft-agent-governance-toolkit-integration`
- Contro1 Requests API: `https://contro1.com/docs/requests-api`
- Contro1 Webhooks: `https://contro1.com/docs/webhooks`
- Contro1 audit/cases docs: `https://contro1.com/docs/audit-records-and-cases`
- Contro1 llms.txt: `https://contro1.com/llms.txt`
- Companion repo examples: `https://github.com/contro1-hq/contro1-microsoft-agent-governance-toolkit-integration`

Treat Microsoft AGT names and APIs as source-specific. If the installed package, language SDK, or policy result shape differs from the examples, adapt to the local code and cite the local interface in your implementation notes.

## Integration Goal

Turn every Microsoft AGT `require_approval` policy decision into a managed Contro1 request:

1. Microsoft AGT evaluates policy before a tool/action runs.
2. If AGT allows the action, the action may continue and may optionally emit an audit-only Contro1 record.
3. If AGT denies the action, fail closed and do not ask Contro1 to override policy.
4. If AGT requires approval, create a Contro1 request with policy evidence.
5. Contro1 routes the request, enforces reviewer comment rules, records evidence, tracks SLA/escalation, and sends a signed webhook.
6. The customer runtime verifies the signed webhook and resumes only on an approved decision.

## Discovery Checklist

Inspect the customer repo for:

- Microsoft AGT packages, imports, wrappers, CLI usage, and policy files.
- Policy files containing effects/actions such as `allow`, `deny`, and `require_approval`.
- Tool-call execution boundaries: wrappers, decorators, middleware, queue workers, agent runners, or workflow nodes.
- Existing human approval logic, callback URLs, webhooks, event queues, and retry/dedupe tables.
- Existing request IDs, run IDs, workflow IDs, trace IDs, tenant/account IDs, and environment labels.
- Existing secrets management for API keys and webhook signing secrets.
- Test framework and the safest sandbox action to run end to end.

After discovery, explain the planned insertion point and ask before making invasive changes.

## Implementation Rules

- Keep Microsoft AGT as the policy source. Do not build a local policy engine in Contro1 integration code.
- Add a thin bridge module or adapter. Avoid scattering raw Contro1 API calls across tool implementations.
- Preserve AGT policy details in `policy_context`; do not convert them into local enforcement logic.
- Use deterministic idempotency with `external_request_id` and/or `Idempotency-Key`.
- Include enough source metadata to identify the agent, framework, run, workflow, environment, and tool/action.
- Resume only after a verified signed Contro1 webhook with an approved status.
- Fail closed on denied, cancelled, timed out, expired, invalid signature, stale timestamp, duplicate callback, missing correlation, or unknown status.
- Never resume a protected action from a browser, local comment, unsigned endpoint, or polling result unless the application already has a verified secure polling path.
- Keep existing clients backward compatible.

## Contro1 Request Mapping

When AGT returns `require_approval`, create a Contro1 request with this shape:

```json
{
  "title": "Approve governed tool call: send_email",
  "request_type": "approval",
  "source": {
    "integration": "microsoft-agent-governance-toolkit",
    "framework": "microsoft-agt",
    "agent_id": "agent_customer_ops",
    "agent_name": "Customer Ops Agent",
    "workflow_id": "customer-outreach",
    "run_id": "run_123",
    "environment": "production"
  },
  "context": {
    "tool_name": "send_email",
    "action_type": "external_send",
    "resource": "customer:c_8821",
    "summary": "Send account update email to customer c_8821",
    "arguments_redacted": {
      "to": "customer@example.com",
      "template": "account_update"
    }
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
  "external_request_id": "agt:run_123:send_email:customer:c_8821",
  "correlation_id": "case_customer_outreach_123"
}
```

Mapping guidance:

- `policy_context.source`: use `microsoft_agt`.
- `policy_context.policy_name`: use the AGT policy document name or file name.
- `policy_context.rule_id`: use the matched AGT rule name/id.
- `policy_context.rule_reason`: use the AGT rule description/reason.
- `policy_context.policy_version`: use policy version, commit SHA, release version, or config version when available.
- `policy_context.enforcement`: use `require_approval`.
- `policy_trigger`: keep a short human-readable trigger string for legacy clients and timelines.
- `approval_comment_required`: set true for high/critical risk or when the policy says reviewer justification is mandatory.

Keep provenance separate inside `context`: the tool input the bridge captured directly from the AGT-evaluated call (`tool_name`, `tool_input`, `resource`) is a `machine_observed` fact; any free-text reason the agent itself supplied belongs in an `agent_reported` block. `agent_reported` text must never change `risk_level`, routing, or the AGT policy decision - it only informs the human reviewer, since a prompt-injected agent can produce a very persuasive justification. See https://contro1.com/docs/requests-api.

## Six Bridge Capabilities

Implement these on top of the minimal bridge above when the customer wants full coverage (see `examples/python/agt_bridge_full.py` for a worked example, and https://contro1.com/docs/microsoft-agent-governance-toolkit-integration):

1. **Full verdict coverage** - map every AGT verdict, not just `require_approval`. `permit` -> audit record, `action: "agt.tool_permitted"`, `outcome: "success"`. `forbid` -> audit record, `action: "agt.tool_forbidden"`, `outcome: "blocked"`, `severity: "warning"`. `require_approval` -> the request flow above. All three share one `correlation_id` per run.
2. **Identity bridge** - register the AGT agent DID (`did:mesh:...`) as `actor.agent_id` on every record/request, and sync the AGT trust score into `machine_observed.trust_score` and source metadata on every record.
3. **Trust-aware quorum** - add a helper that maps trust score to `approval_policy`: `< 400` -> `{mode: "threshold", required_approvals: 2, required_roles: ["security"], separation_of_duties: true}`; `< 700` -> `{mode: "single"}`; `>= 700` -> an audit-only path (no human gate, still logged). Never let trust score turn a `forbid` into a `permit` - it only shapes how a `require_approval` is reviewed.
4. **Auto provenance + traces** - the interceptor fills `context.machine_observed` (`agent_did`, `trust_score`, `verdict_chain`, `tool_input`) and `agent_reported` as separate blocks, and emits one `trace_id` (`trc_...`) plus a `tool_calls[]` entry per run.
5. **Soft-forbid ask path** - when policy metadata sets `ask_human: true` on a `forbid`, create a free-text request instead (`request_type: "input"`, or shell out to `contro1 ask "<question>" --role <role> --wait --format json`). The agent resumes using the operator's answer, which arrives as `response.decision_type: "respond"` with the text in `response.value`. A `forbid` without `ask_human: true` always stays a hard stop.
6. **Ops** - before deploying `require_approval` policies, run `contro1 requests control-map --file req.json --format json` in CI and fail the build if a required role/quorum is not satisfiable. Build `ai-registry` inventory from a Microsoft AgentMesh export (`examples/python/inventory_sync.py`), mapping AGT trust tier to EU AI Act `risk_category`, then `contro1 ai-registry import inventory.json`. Export signed evidence per agent for audits with `GET /v1/agents/:id/evidence?format=csv` (or `contro1 evidence get <request_id>` per request).

## Webhook Resume Contract

Add or update a callback endpoint that:

1. Reads the raw request body before JSON parsing.
2. Verifies `X-CentCom-Signature` using the configured webhook secret.
3. Verifies `X-CentCom-Timestamp` and rejects stale callbacks.
4. Deduplicates by delivery/request id and local Contro1 request id.
5. Confirms the callback maps to the expected local run/tool/action.
6. Resumes only when the payload status is `approved`.
7. Fails closed and records the reason for every other status.

Pseudo-code:

```text
raw_body = read_raw_body(request)
verify_hmac(raw_body, X-CentCom-Timestamp, X-CentCom-Signature, CONTRO1_WEBHOOK_SECRET)
reject_if_stale(timestamp)
reject_if_duplicate(delivery_id)

payload = parse_json(raw_body)
local_run = load_by_contro1_request_id(payload.request_id)
reject_if_missing_or_mismatched(local_run)

if payload.status == "approved":
    mark_approved(local_run, payload.decision.comment, payload.policy_context)
    resume_protected_action(local_run)
else:
    mark_failed_closed(local_run, payload.status, payload.decision.reason)
```

## Environment Variables

Prefer the customer repo's existing secret naming style. If none exists, use:

```bash
CONTRO1_API_KEY=cc_live_your_key
CONTRO1_BASE_URL=https://api.contro1.com/api/centcom/v1
CONTRO1_WEBHOOK_URL=https://your-app.example.com/webhooks/contro1
CONTRO1_WEBHOOK_SECRET=whsec_your_signing_secret
MICROSOFT_AGT_POLICY_PATH=policies/production-policy.yaml
```

Never commit real keys, webhook secrets, production callback URLs with embedded tokens, or policy files containing sensitive customer data.

## Test Plan

Add tests close to the integration layer:

- AGT `require_approval` maps to one Contro1 request.
- `policy_context` includes source, policy name, rule id, rule reason, version, and enforcement.
- Legacy `policy_trigger` is still populated.
- Idempotency prevents duplicate Contro1 requests for the same run/action.
- High-risk approval without reviewer comment is rejected by Contro1 or represented as an expected API failure.
- Low-risk approval can succeed without comment unless `approval_comment_required` is true.
- Valid signed callback with `approved` resumes the protected action.
- Valid signed callback with denied/cancelled/timed_out fails closed.
- Invalid signature fails closed.
- Stale timestamp fails closed.
- Duplicate callback is ignored after the first accepted delivery.
- Missing or mismatched local correlation fails closed.

Run at least one sandbox end-to-end test with a harmless action that AGT marks as `require_approval`.

## Deliverable Notes

In the final response, include:

- Files changed.
- Where AGT policy decisions enter the bridge.
- The Contro1 request payload fields added.
- The webhook verification/fail-closed behavior.
- Tests run and any tests not run.
- Any customer configuration still required.

Do not claim formal compliance, certification, or Microsoft partnership. Describe the integration accurately as a companion bridge between Microsoft AGT policy decisions and Contro1 human approval workflows.
