"""Example bridge from a Microsoft AGT require_approval result to Contro1.

This file keeps the AGT side intentionally generic: adapt `policy_decision`
to the exact object returned by your Microsoft AGT integration.
"""

from __future__ import annotations

import os
from typing import Any

import requests


CONTRO1_BASE_URL = os.getenv("CONTRO1_BASE_URL", "https://api.contro1.com/api/centcom/v1")
CONTRO1_API_KEY = os.environ["CONTRO1_API_KEY"]
CONTRO1_WEBHOOK_URL = os.environ["CONTRO1_WEBHOOK_URL"]


def create_contro1_approval(policy_decision: dict[str, Any], tool_call: dict[str, Any]) -> dict[str, Any]:
    """Create a Contro1 request when Microsoft AGT requires human approval."""

    policy_name = str(policy_decision.get("policy_name") or "production-policy")
    rule_id = str(policy_decision.get("rule_id") or "unknown-rule")
    rule_reason = str(policy_decision.get("reason") or policy_decision.get("rule_reason") or "Policy requires approval")
    run_id = str(tool_call.get("run_id") or tool_call.get("id") or rule_id)
    tool_name = str(tool_call.get("name") or tool_call.get("tool_name") or "tool_call")

    body = {
        "title": f"Approve governed tool call: {tool_name}",
        "request_type": "approval",
        "source": {
            "integration": "microsoft-agent-governance-toolkit",
            "framework": "microsoft-agt",
            "workflow_id": str(tool_call.get("workflow_id") or "agent-workflow"),
            "run_id": run_id,
        },
        "context": {
            "tool_name": tool_name,
            "tool_input": tool_call.get("input"),
            "action_type": str(tool_call.get("action_type") or tool_name),
            "resource": str(tool_call.get("resource") or ""),
            "environment": str(tool_call.get("environment") or "production"),
            "summary": str(tool_call.get("summary") or rule_reason),
        },
        "continuation": {"mode": "decision", "webhook_url": CONTRO1_WEBHOOK_URL},
        "risk_level": str(policy_decision.get("risk_level") or "high"),
        "policy_trigger": rule_reason,
        "policy_context": {
            "source": "microsoft_agt",
            "policy_name": policy_name,
            "rule_id": rule_id,
            "rule_reason": rule_reason,
            "policy_version": str(policy_decision.get("policy_version") or ""),
            "enforcement": "require_approval",
        },
        "approval_comment_required": bool(policy_decision.get("approval_comment_required", True)),
        "external_request_id": f"agt:{run_id}:{rule_id}",
        "correlation_id": str(tool_call.get("case_id") or tool_call.get("correlation_id") or run_id),
        "routing": policy_decision.get("routing") or {"required_role": "manager", "priority": "urgent"},
    }

    response = requests.post(
        f"{CONTRO1_BASE_URL}/requests",
        json=body,
        headers={
            "Authorization": f"Bearer {CONTRO1_API_KEY}",
            "Content-Type": "application/json",
            "Idempotency-Key": body["external_request_id"],
        },
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


if __name__ == "__main__":
    example_policy_decision = {
        "decision": "require_approval",
        "policy_name": "production-policy",
        "policy_version": "2026-05-28",
        "rule_id": "require-approval-for-send-email",
        "reason": "Outbound customer email requires human approval.",
        "risk_level": "high",
        "approval_comment_required": True,
        "routing": {"required_role": "support-manager", "priority": "urgent", "sla_minutes": 10},
    }
    example_tool_call = {
        "id": "toolcall_123",
        "run_id": "run_123",
        "workflow_id": "customer-outreach",
        "name": "send_email",
        "action_type": "external_send",
        "resource": "customer:c_8821",
        "environment": "production",
        "summary": "Send account update email to customer c_8821",
        "input": {"customer_id": "c_8821", "template": "account-update"},
    }

    if example_policy_decision["decision"] == "require_approval":
        print(create_contro1_approval(example_policy_decision, example_tool_call))
