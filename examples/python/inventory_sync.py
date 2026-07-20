"""Build a Contro1 AI Registry inventory.json from a Microsoft AgentMesh
agent export.

Capability 6 (ops): map every AgentMesh-registered agent onto an
`ai_systems_found` entry, using each agent's AGT trust tier as a starting
point for the EU AI Act `risk_category` classification. This is a heuristic
seed for `contro1 ai-registry import` - review and adjust `risk_category`
per system before treating it as a compliance record. It is an operational
indicator, not a legal classification.

Usage:
    python inventory_sync.py agentmesh_export.json -o inventory.json
    contro1 ai-registry import inventory.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from typing import Any, Optional


# AgentMesh trust score -> starting EU AI Act risk_category. Lower trust
# means less identity assurance and less predictable behavior, so it starts
# in a higher-scrutiny bucket. An agent whose AGT policy already reaches
# forbid/require_approval outcomes always lands in high_risk_candidate
# regardless of trust score - see `has_high_risk_actions` below.
TRUST_SCORE_RISK_CATEGORY: tuple[tuple[int, str], ...] = (
    (400, "high_risk_candidate"),
    (700, "gpai_dependency"),
)
DEFAULT_RISK_CATEGORY = "minimal_risk"


def risk_category_for_agent(trust_score: int, has_high_risk_actions: bool) -> str:
    if has_high_risk_actions:
        return "high_risk_candidate"
    for threshold, category in TRUST_SCORE_RISK_CATEGORY:
        if trust_score < threshold:
            return category
    return DEFAULT_RISK_CATEGORY


def priority_for_trust(trust_score: int) -> str:
    if trust_score < 400:
        return "now"
    if trust_score < 700:
        return "soon"
    return "monitor"


def agent_to_system(agent: dict[str, Any]) -> dict[str, Any]:
    """Map one AgentMesh agent record onto an ai_systems_found item."""
    trust_score = int(agent.get("trust_score", 1000))
    has_high_risk_actions = bool(agent.get("has_forbid_or_approval_actions", False))
    name = str(agent.get("display_name") or agent.get("agent_did") or "unnamed-agent")

    return {
        "name": name,
        "description": str(agent.get("description", "")),
        "environment": str(agent.get("environment", "production")),
        "owner": str(agent.get("owner") or agent.get("team") or ""),
        "risk_category": risk_category_for_agent(trust_score, has_high_risk_actions),
        "priority": priority_for_trust(trust_score),
        "files": list(agent.get("source_files", [])),
        "evidence": f"AgentMesh DID {agent.get('agent_did', '')}, trust_score={trust_score}",
        "provider": str(agent.get("provider") or "microsoft-agent-governance-toolkit"),
        "model": str(agent.get("model", "")),
        "needs_customer_confirmation": trust_score < 400,
    }


def build_inventory(agents: list[dict[str, Any]]) -> dict[str, Any]:
    systems = [agent_to_system(agent) for agent in agents]

    unreviewed_autonomous_agents = [
        (agent, system)
        for agent, system in zip(agents, systems)
        if not agent.get("has_forbid_or_approval_actions", False) and agent.get("acts_autonomously", True)
    ]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scanner": "contro1-microsoft-agent-governance-toolkit-integration/inventory_sync",
        "ai_systems_found": systems,
        "missing_user_disclosures": [],
        "ai_generated_content_without_labeling_or_review": [],
        "agent_actions_without_human_approval": [
            {
                "name": system["name"],
                "files": system["files"],
                "recommended_fix": "Route this agent's tool calls through the AGT bridge require_approval path.",
                "contro1_control": "Human approval workflow",
                "contro1_implementation": "See examples/python/agt_bridge_full.py in this repo.",
                "risk_category": system["risk_category"],
            }
            for _agent, system in unreviewed_autonomous_agents
        ],
        "missing_audit_trails": [],
        "model_and_vendor_usage": [],
        "sensitive_ai_uses": [],
    }


def load_agentmesh_export(path: str) -> list[dict[str, Any]]:
    """Read an AgentMesh agent export.

    Expected shape (pseudocode - adapt to your AgentMesh admin API/export):
    `{"agents": [{"agent_did": "did:mesh:...", "trust_score": 850, ...}]}`
    or a bare JSON array of the same agent objects.
    """
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if isinstance(data, list):
        return list(data)
    return list(data.get("agents", []))


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agentmesh_export", help="Path to an AgentMesh agent export JSON file")
    parser.add_argument("-o", "--output", default="inventory.json", help="Output inventory.json path")
    args = parser.parse_args(argv)

    agents = load_agentmesh_export(args.agentmesh_export)
    inventory = build_inventory(agents)

    with open(args.output, "w", encoding="utf-8") as handle:
        json.dump(inventory, handle, indent=2)

    print(f"Wrote {len(inventory['ai_systems_found'])} systems to {args.output}")
    print(f"Next: contro1 ai-registry import {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
