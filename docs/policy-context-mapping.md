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
