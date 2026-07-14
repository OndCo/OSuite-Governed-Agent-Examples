"""
Dependency-free draft for an action-bound Microsoft Agent Framework sample.

The upstream version should use the framework's native tool-approval workflow.
This local draft keeps the governance object visible: approval is over an
action hash, not over a plain-language summary.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone


def stable_hash(payload: dict) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def create_action_envelope(tool_name: str, target: str, effect: str) -> dict:
    envelope = {
        "schema_version": "osuite.action_envelope.v1",
        "actor": {"id": "agent:microsoft-agent-framework", "type": "agent"},
        "runtime": {"id": "runtime:microsoft-agent-framework", "family": "microsoft-agent-framework"},
        "action": {
            "kind": f"tool.{tool_name}",
            "goal": f"Run {tool_name} against {target}",
            "targets": [{"type": "resource", "value": target}],
            "effects": [effect],
        },
        "policy": {"profile": "enterprise_tool_approval", "version": "2026-07-15"},
    }
    envelope["action_hash"] = stable_hash(envelope)
    return envelope


def local_reviewer(envelope: dict) -> dict:
    effects = envelope["action"]["effects"]
    verdict = "approved" if effects == ["read_only"] else "requires_approval"
    return {
        "verdict": verdict,
        "reason": "Read-only action allowed locally." if verdict == "approved" else "Side-effecting tool requires approval.",
        "action_hash": envelope["action_hash"],
        "reviewer": {"id": "system:local-reviewer", "type": "system"},
    }


def create_approval_lease(envelope: dict, decision: dict) -> dict | None:
    if decision["verdict"] != "approved":
        return None

    issued_at = datetime.now(timezone.utc)
    lease = {
        "schema_version": "osuite.approval_lease.v1",
        "action_hash": envelope["action_hash"],
        "decision": "approved",
        "reviewer": decision["reviewer"],
        "issued_at": issued_at.isoformat(),
        "expires_at": (issued_at + timedelta(minutes=5)).isoformat(),
    }
    lease["lease_hash"] = stable_hash(lease)
    return lease


def verify_lease(envelope: dict, lease: dict | None) -> bool:
    return bool(lease and lease["action_hash"] == envelope["action_hash"] and lease["decision"] == "approved")


def main() -> None:
    for tool_name, target, effect in [
        ("inspect_ticket", "ticket:1234", "read_only"),
        ("publish_release", "prod/service-a", "production_deployment"),
    ]:
        envelope = create_action_envelope(tool_name, target, effect)
        decision = local_reviewer(envelope)
        lease = create_approval_lease(envelope, decision)
        print(
            json.dumps(
                {
                    "tool": tool_name,
                    "verdict": decision["verdict"],
                    "action_hash": envelope["action_hash"],
                    "executable": verify_lease(envelope, lease),
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
