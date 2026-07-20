# Policy Context Mapping

Use `policy_context` to preserve the policy engine evidence that caused a human approval.

| Contro1 field | Meaning | Example |
| --- | --- | --- |
| `source` | Policy engine or integration source | `microsoft_agt` |
| `policy_name` | Policy file or policy set name | `production-policy` |
| `rule_id` | Stable rule identifier | `require-approval-for-send-email` |
| `rule_reason` | Human-readable reason | `Outbound customer email requires human approval` |
| `policy_version` | Policy version, commit, date, or release tag | `2026-05-28` |
| `enforcement` | Policy decision mode | `require_approval` |

Recommended request fields:

```json
{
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
  "approval_comment_required": true
}
```

`policy_context` is evidence metadata. It does not make Contro1 a policy engine and does not replace Microsoft AGT enforcement.

## Provenance Inside `context`

Separate machine-observed facts from agent-written text in the request `context`: the tool input the bridge captured directly from the AGT-evaluated call belongs in a `machine_observed` block, while any justification the agent itself wrote belongs in an `agent_reported` block. `agent_reported` text must never change `risk_level`, routing, or the AGT policy decision - it only informs the human reviewer, since a prompt-injected agent can produce a very persuasive justification. Full pattern: https://contro1.com/docs/requests-api.

## Verdict to Contro1 Record Mapping

Every Microsoft AGT verdict maps to exactly one Contro1 record type, so full verdict coverage means no tool call goes unrecorded. All records/requests from one run share a single `correlation_id`. See https://contro1.com/docs/microsoft-agent-governance-toolkit-integration.

| AGT verdict | Contro1 record | `action` / `request_type` | `outcome` | `severity` | Notes |
| --- | --- | --- | --- | --- | --- |
| `permit` | Audit record | `agt.tool_permitted` | `success` | `info` | Logged, not routed to a human. |
| `forbid` (no `ask_human`) | Audit record | `agt.tool_forbidden` | `blocked` | `warning` | Hard stop; never becomes a request. |
| `forbid` with policy metadata `ask_human: true` | Request | `request_type: "input"` (or CLI `contro1 ask`) | n/a | n/a | Soft-forbid: the agent resumes with the operator's `response.value` text, decision itself stays a forbid. |
| `require_approval` | Request | `request_type: "approval"` | n/a | n/a | `approval_policy` shaped by trust-aware quorum (see `examples/python/agt_bridge_full.py`); at high trust this can route to an audit-only record instead of a human gate. |

Every record and request in this table also carries `policy_context` from the table above, plus `trace_id` and a `tool_calls[]` entry - see the Auto Provenance section of the coding-agent skill for the exact field list.
