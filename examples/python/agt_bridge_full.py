"""Full-capability bridge between Microsoft AGT and Contro1.

This single file wires up an AGT ToolCallInterceptor-style wrapper that
covers:

1. Full verdict coverage - permit, forbid, and require_approval each
   produce the matching Contro1 record, and every record from one tool-call
   run shares one correlation_id.
2. Identity bridge - the AGT agent DID becomes actor.agent_id on every
   record/request, and the AGT trust score is synced onto every record.
3. Trust-aware quorum - the AGT trust score picks the approval_policy shape
   for a require_approval verdict (or downgrades it to an audit-only path
   for very high trust, see `trust_aware_quorum` below).
4. Auto provenance + traces - machine_observed and agent_reported are kept
   in separate blocks, and every run gets its own trace_id plus a
   tool_calls[] entry.
5. Soft-forbid ask path - a forbid tagged with policy metadata
   `ask_human: true` becomes a free-text request instead of a hard stop;
   a hard forbid (no `ask_human` flag) always stays hard.

Microsoft AGT interfaces below (`ToolCallInterceptor`, `PolicyVerdict`,
`evaluate_policy`) are PSEUDOCODE stand-ins: adapt them to whatever your
installed `agent-governance-toolkit` package actually exposes. The Contro1
calls are real and use the same plain `requests` pattern as
microsoft_agt_contro1_bridge.py in this repo.

Hard rule, enforced throughout this file: `agent_reported` text (anything
the agent itself wrote, such as a justification) never changes
`risk_level`, routing, or the AGT policy decision. It is stored purely for
the human reviewer, since a prompt-injected agent can produce a very
persuasive justification.
"""

from __future__ import annotations

import os
import time
import uuid
from typing import Any, Optional

import requests


CONTRO1_BASE_URL = os.getenv("CONTRO1_BASE_URL", "https://api.contro1.com/api/centcom/v1")
CONTRO1_API_KEY = os.environ["CONTRO1_API_KEY"]
CONTRO1_WEBHOOK_URL = os.environ["CONTRO1_WEBHOOK_URL"]

HEADERS = {
    "Authorization": f"Bearer {CONTRO1_API_KEY}",
    "Content-Type": "application/json",
}


# --------------------------------------------------------------------------
# Microsoft AGT interfaces (PSEUDOCODE) - these stand in for the real SDK
# types. Replace with the actual imports from `agent-governance-toolkit`
# once you know which package/version the target app uses.
# --------------------------------------------------------------------------


class PolicyVerdict:  # pseudocode: real type ships with Microsoft AGT
    """Stand-in for the AGT policy evaluation result."""

    def __init__(
        self,
        effect: str,  # "permit" | "forbid" | "require_approval"
        policy_name: str,
        rule_id: str,
        rule_reason: str,
        policy_version: str = "",
        risk_level: str = "medium",
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        self.effect = effect
        self.policy_name = policy_name
        self.rule_id = rule_id
        self.rule_reason = rule_reason
        self.policy_version = policy_version
        self.risk_level = risk_level
        self.metadata = metadata or {}


class ToolCallInterceptor:  # pseudocode: real base class ships with Microsoft AGT
    """Stand-in for the AGT interceptor base class your app registers."""

    def before_tool_call(self, tool_call: dict[str, Any]) -> PolicyVerdict:
        raise NotImplementedError


def evaluate_policy(tool_call: dict[str, Any]) -> PolicyVerdict:  # pseudocode
    """Placeholder for the real Microsoft AGT policy evaluation call, e.g.
    `agt_client.evaluate(tool_call)`. Swap this for your actual AGT SDK call.
    """
    raise NotImplementedError("Wire this up to your Microsoft AGT policy evaluation call")


# --------------------------------------------------------------------------
# Capability 3: trust-aware quorum
# --------------------------------------------------------------------------


def trust_aware_quorum(trust_score: int) -> dict[str, Any]:
    """Map an AGT identity trust score onto a Contro1 decision path.

    - trust_score < 400: low trust, threshold approval with a security
      reviewer and separation of duties.
    - trust_score < 700: single approver is enough.
    - trust_score >= 700: audit-only path, no human gate.

    This only ever shapes *how* a require_approval verdict is reviewed
    (or, for very high trust, whether it needs a human gate at all). It
    never turns a `forbid` into a `permit` - that decision always stays
    with Microsoft AGT.
    """
    if trust_score < 400:
        return {
            "path": "approval",
            "approval_policy": {
                "mode": "threshold",
                "required_approvals": 2,
                "required_roles": ["security"],
                "separation_of_duties": True,
            },
        }
    if trust_score < 700:
        return {"path": "approval", "approval_policy": {"mode": "single"}}
    return {"path": "audit_only"}


# --------------------------------------------------------------------------
# Shared helpers
# --------------------------------------------------------------------------


def new_trace_id() -> str:
    """capability 4: one trace_id per tool-call run."""
    return f"trc_{uuid.uuid4().hex}"


def run_correlation_id(tool_call: dict[str, Any]) -> str:
    """capability 1: every record/request for one run shares this id."""
    run_id = str(tool_call.get("run_id") or tool_call.get("id") or uuid.uuid4().hex)
    return str(tool_call.get("correlation_id") or f"run_{run_id}")


def machine_observed(agent_did: str, trust_score: int, verdict_chain: list[str], tool_call: dict[str, Any]) -> dict[str, Any]:
    """capability 4: facts the bridge captured directly - never agent-authored text."""
    return {
        "agent_did": agent_did,
        "trust_score": trust_score,
        "verdict_chain": verdict_chain,
        "tool_input": tool_call.get("input"),
    }


def tool_call_entry(tool_call: dict[str, Any]) -> dict[str, Any]:
    return {
        "tool_name": tool_call.get("name") or tool_call.get("tool_name"),
        "tool_input": tool_call.get("input"),
    }


def policy_context_for(verdict: PolicyVerdict, enforcement: str) -> dict[str, Any]:
    return {
        "source": "microsoft_agt",
        "policy_name": verdict.policy_name,
        "rule_id": verdict.rule_id,
        "rule_reason": verdict.rule_reason,
        "policy_version": verdict.policy_version,
        "enforcement": enforcement,
    }


class Contro1AGTBridge(ToolCallInterceptor):
    """Wraps Microsoft AGT policy evaluation with the full Contro1 loop.

    `agent_did` (capability 2) is the AGT identity, for example
    `did:mesh:customer-ops-agent`. It becomes `actor.agent_id` on every
    audit record and request this bridge creates, and its trust score is
    synced onto every record via `machine_observed.trust_score` and the
    `source.agent_trust_score` metadata field. If your Contro1 plan also
    tracks per-agent metadata separately, mirror `trust_score` there too.
    """

    def __init__(self, agent_did: str, agent_name: str = "AGT Agent"):
        self.agent_did = agent_did
        self.agent_name = agent_name

    def _actor(self) -> dict[str, Any]:
        return {"agent_id": self.agent_did, "agent_name": self.agent_name}

    def _source(self, tool_call: dict[str, Any], trust_score: int) -> dict[str, Any]:
        return {
            "integration": "microsoft-agent-governance-toolkit",
            "framework": "microsoft-agt",
            "workflow_id": str(tool_call.get("workflow_id") or "agent-workflow"),
            "run_id": str(tool_call.get("run_id") or tool_call.get("id") or ""),
            "agent_trust_score": trust_score,
        }

    # ---- entry point --------------------------------------------------

    def before_tool_call(self, tool_call: dict[str, Any]) -> dict[str, Any]:
        """Evaluate policy, then route the verdict to the matching Contro1 path."""
        verdict = evaluate_policy(tool_call)  # pseudocode: real AGT call
        correlation_id = run_correlation_id(tool_call)
        trace_id = new_trace_id()
        trust_score = int(tool_call.get("agent_trust_score", 1000))
        verdict_chain = list(verdict.metadata.get("verdict_chain") or [verdict.rule_id])

        if verdict.effect == "permit":
            return self._handle_permit(tool_call, verdict, correlation_id, trace_id, trust_score, verdict_chain)
        if verdict.effect == "forbid":
            return self._handle_forbid(tool_call, verdict, correlation_id, trace_id, trust_score, verdict_chain)
        if verdict.effect == "require_approval":
            return self._handle_require_approval(tool_call, verdict, correlation_id, trace_id, trust_score, verdict_chain)
        raise ValueError(f"Unknown AGT verdict effect: {verdict.effect}")

    # ---- capability 1: full verdict coverage ---------------------------

    def _log_audit_record(
        self,
        action: str,
        summary: str,
        outcome: str,
        severity: str,
        tool_call: dict[str, Any],
        verdict: PolicyVerdict,
        correlation_id: str,
        trace_id: str,
        trust_score: int,
        verdict_chain: list[str],
        enforcement: str,
        agent_reported: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "action": action,
            "summary": summary,
            "source": self._source(tool_call, trust_score),
            "actor": self._actor(),
            "outcome": outcome,
            "severity": severity,
            "correlation_id": correlation_id,
            "trace_id": trace_id,
            "tool_calls": [tool_call_entry(tool_call)],
            "policy_context": policy_context_for(verdict, enforcement),
            # capability 4: machine_observed vs agent_reported stay separate.
            "decision_context": {
                "machine_observed": machine_observed(self.agent_did, trust_score, verdict_chain, tool_call),
            },
        }
        if agent_reported:
            # Hard rule: agent_reported never changes outcome/severity/risk_level/routing above.
            body["decision_context"]["agent_reported"] = agent_reported

        response = requests.post(f"{CONTRO1_BASE_URL}/audit-records", json=body, headers=HEADERS, timeout=30)
        response.raise_for_status()
        return response.json()

    def _handle_permit(
        self,
        tool_call: dict[str, Any],
        verdict: PolicyVerdict,
        correlation_id: str,
        trace_id: str,
        trust_score: int,
        verdict_chain: list[str],
    ) -> dict[str, Any]:
        record = self._log_audit_record(
            action="agt.tool_permitted",
            summary=f"AGT permitted {tool_call.get('name')}",
            outcome="success",
            severity="info",
            tool_call=tool_call,
            verdict=verdict,
            correlation_id=correlation_id,
            trace_id=trace_id,
            trust_score=trust_score,
            verdict_chain=verdict_chain,
            enforcement="permit",
        )
        return {"decision": "permit", "audit_record": record}

    def _handle_forbid(
        self,
        tool_call: dict[str, Any],
        verdict: PolicyVerdict,
        correlation_id: str,
        trace_id: str,
        trust_score: int,
        verdict_chain: list[str],
    ) -> dict[str, Any]:
        if verdict.metadata.get("ask_human"):
            # capability 5: soft-forbid ask path.
            answer = self._soft_forbid_ask(tool_call, verdict, correlation_id, trace_id)
            return {"decision": "forbid_ask_human", "resume_input": answer}

        # Hard forbid: no ask_human flag, so this always stays hard.
        record = self._log_audit_record(
            action="agt.tool_forbidden",
            summary=f"AGT forbade {tool_call.get('name')}: {verdict.rule_reason}",
            outcome="blocked",
            severity="warning",
            tool_call=tool_call,
            verdict=verdict,
            correlation_id=correlation_id,
            trace_id=trace_id,
            trust_score=trust_score,
            verdict_chain=verdict_chain,
            enforcement="forbid",
        )
        return {"decision": "forbid", "audit_record": record}

    def _handle_require_approval(
        self,
        tool_call: dict[str, Any],
        verdict: PolicyVerdict,
        correlation_id: str,
        trace_id: str,
        trust_score: int,
        verdict_chain: list[str],
    ) -> dict[str, Any]:
        quorum = trust_aware_quorum(trust_score)  # capability 3

        if quorum["path"] == "audit_only":
            # Very high trust: still fully evidenced, but no human gate.
            record = self._log_audit_record(
                action="agt.tool_require_approval_audited",
                summary=(
                    f"AGT required approval for {tool_call.get('name')}, "
                    f"routed to audit-only under trust-aware quorum (trust_score={trust_score})"
                ),
                outcome="success",
                severity="info",
                tool_call=tool_call,
                verdict=verdict,
                correlation_id=correlation_id,
                trace_id=trace_id,
                trust_score=trust_score,
                verdict_chain=verdict_chain,
                enforcement="require_approval",
            )
            return {"decision": "require_approval_audit_only", "audit_record": record}

        agent_reported = tool_call.get("agent_reported_justification")
        body: dict[str, Any] = {
            "title": f"Approve governed tool call: {tool_call.get('name')}",
            "request_type": "approval",
            "actor": self._actor(),
            "routing": {"required_role": quorum["approval_policy"].get("required_roles", ["manager"])[0] if quorum["approval_policy"].get("required_roles") else "manager"},
            "approval_policy": quorum["approval_policy"],
            "context": {
                "tool_name": tool_call.get("name"),
                "tool_input": tool_call.get("input"),
                "action_type": str(tool_call.get("action_type") or tool_call.get("name")),
                "resource": str(tool_call.get("resource") or ""),
                "environment": str(tool_call.get("environment") or "production"),
                "summary": str(tool_call.get("summary") or verdict.rule_reason),
                # capability 4: kept separate, agent_reported never changes risk_level/routing/enforcement.
                "machine_observed": machine_observed(self.agent_did, trust_score, verdict_chain, tool_call),
                "agent_reported": {"justification": agent_reported} if agent_reported else {},
            },
            "risk_level": verdict.risk_level,
            "policy_trigger": verdict.rule_reason,
            "policy_context": policy_context_for(verdict, "require_approval"),
            "trace_id": trace_id,
            "tool_calls": [tool_call_entry(tool_call)],
            "continuation": {"mode": "decision", "webhook_url": CONTRO1_WEBHOOK_URL},
            "external_request_id": f"agt:{trace_id}:{verdict.rule_id}",
            "correlation_id": correlation_id,
        }

        response = requests.post(
            f"{CONTRO1_BASE_URL}/requests",
            json=body,
            headers={**HEADERS, "Idempotency-Key": body["external_request_id"]},
            timeout=30,
        )
        response.raise_for_status()
        return {"decision": "require_approval", "request": response.json()}

    # ---- capability 5: soft-forbid ask path ----------------------------

    def _soft_forbid_ask(
        self,
        tool_call: dict[str, Any],
        verdict: PolicyVerdict,
        correlation_id: str,
        trace_id: str,
    ) -> str:
        """Convert a forbid tagged `ask_human: true` into a free-text request.

        Equivalent one-liner from a shell or agent runtime instead of the
        HTTP calls below:

            contro1 ask "<question>" --role manager --wait --format json

        Either way, the operator's answer arrives with
        response.decision_type == "respond" and the text in response.value.
        """
        question = (
            f"Microsoft AGT forbids '{tool_call.get('name')}' under rule "
            f"{verdict.rule_id} ({verdict.rule_reason}). Provide input to proceed, "
            "or leave the request unanswered to keep it blocked."
        )
        body = {
            "title": f"Human input needed: {tool_call.get('name')}",
            "request_type": "input",
            "actor": self._actor(),
            "routing": {"required_role": verdict.metadata.get("ask_human_role", "manager")},
            "context": {
                "tool_name": tool_call.get("name"),
                "tool_input": tool_call.get("input"),
                "action_type": str(tool_call.get("action_type") or tool_call.get("name")),
                "resource": str(tool_call.get("resource") or ""),
                "environment": str(tool_call.get("environment") or "production"),
                "summary": question,
            },
            "risk_level": verdict.risk_level,
            "policy_trigger": verdict.rule_reason,
            "policy_context": policy_context_for(verdict, "forbid_ask_human"),
            "trace_id": trace_id,
            "external_request_id": f"agt:{trace_id}:ask",
            "correlation_id": correlation_id,
        }
        response = requests.post(
            f"{CONTRO1_BASE_URL}/requests",
            json=body,
            headers={**HEADERS, "Idempotency-Key": body["external_request_id"]},
            timeout=30,
        )
        response.raise_for_status()
        created = response.json()
        request_id = str(created.get("id") or created.get("request_id") or "")
        return self._wait_for_response(request_id)

    def _wait_for_response(self, request_id: str, timeout_seconds: int = 600, poll_seconds: int = 3) -> str:
        """Poll until the human responds, then return response.value as the resume input."""
        deadline = time.time() + timeout_seconds
        while time.time() < deadline:
            resp = requests.get(f"{CONTRO1_BASE_URL}/requests/{request_id}", headers=HEADERS, timeout=30)
            resp.raise_for_status()
            data = resp.json()
            response = data.get("response") or {}
            if response.get("decision_type") == "respond":
                return str(response.get("value", ""))
            if data.get("status") in {"denied", "cancelled", "timed_out"}:
                raise RuntimeError(f"Soft-forbid ask ended without a response: {data.get('status')}")
            time.sleep(poll_seconds)
        raise TimeoutError("Timed out waiting for a human response to the soft-forbid ask")


if __name__ == "__main__":
    # Demo: exercise all three verdict paths against stub AGT policy results.
    # This performs real HTTP calls once CONTRO1_API_KEY/CONTRO1_WEBHOOK_URL
    # are set - point it at a sandbox org before running against production.
    bridge = Contro1AGTBridge(agent_did="did:mesh:customer-ops-agent", agent_name="Customer Ops Agent")

    def fake_evaluate(tool_call: dict[str, Any]) -> PolicyVerdict:
        name = tool_call.get("name")
        if name == "list_orders":
            return PolicyVerdict("permit", "production-policy", "allow-read-only", "Read-only tool calls are allowed")
        if name == "delete_account":
            return PolicyVerdict(
                "forbid",
                "production-policy",
                "forbid-destructive-write",
                "Destructive account deletion is never auto-approved",
                risk_level="critical",
                metadata={"ask_human": True, "ask_human_role": "support-manager"},
            )
        return PolicyVerdict(
            "require_approval",
            "production-policy",
            "require-approval-for-send-email",
            "Outbound customer email requires human approval",
            policy_version="2026-05-28",
            risk_level="high",
        )

    globals()["evaluate_policy"] = fake_evaluate  # wire the stub into before_tool_call() for this demo

    print(bridge.before_tool_call({"name": "list_orders", "run_id": "run_1", "agent_trust_score": 950}))
    print(bridge.before_tool_call({"name": "delete_account", "run_id": "run_2", "agent_trust_score": 300}))
    print(
        bridge.before_tool_call(
            {"name": "send_email", "run_id": "run_3", "agent_trust_score": 550, "resource": "customer:c_8821"}
        )
    )
