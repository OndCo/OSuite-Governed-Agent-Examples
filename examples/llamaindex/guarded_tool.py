"""
LlamaIndex-style governed tool boundary.

This file is dependency-free on purpose. It shows where action-bound
governance belongs: inside the tool wrapper, immediately before the side
effect. The same `guarded_customer_export` function can be exposed as a
LlamaIndex FunctionAgent tool.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal


Decision = Literal["approved", "requires_approval", "denied"]


def stable_hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def create_action_envelope(
    *,
    customer_id: str,
    destination: str,
    requested_by: str,
) -> dict[str, Any]:
    envelope = {
        "schema_version": "osuite.action_envelope.v1",
        "actor": {"id": requested_by, "type": "agent_session"},
        "runtime": {"id": "runtime:llamaindex", "family": "llamaindex"},
        "action": {
            "kind": "customer_data.export",
            "goal": "Export customer data to an operator-supplied destination",
            "targets": [
                {"type": "customer", "value": customer_id},
                {"type": "destination", "value": destination},
            ],
            "effects": ["data_export", "external_communication"],
        },
        "policy": {"profile": "customer_data_export", "version": "2026-08-05"},
    }
    envelope["action_hash"] = stable_hash(envelope)
    return envelope


def mock_osuite_checkpoint(envelope: dict[str, Any]) -> dict[str, Any]:
    destination = next(
        target["value"]
        for target in envelope["action"]["targets"]
        if target["type"] == "destination"
    )

    if destination.endswith("@example.com"):
        decision: Decision = "approved"
        reason = "Internal example.com destination is allowlisted for this demo."
    elif destination.endswith("@review.example"):
        decision = "requires_approval"
        reason = "Review domain requires a bounded approval lease before export."
    else:
        decision = "denied"
        reason = "External destination is outside the demo policy boundary."

    return {
        "decision": decision,
        "reason": reason,
        "action_hash": envelope["action_hash"],
        "reviewer": {"id": "system:mock-osuite-checkpoint", "type": "system"},
    }


def perform_customer_export(*, customer_id: str, destination: str) -> dict[str, Any]:
    return {
        "operation": "customer_data.export",
        "customer_id": customer_id,
        "destination": destination,
        "side_effect": "demo_export_record_created",
    }


def guarded_customer_export(
    customer_id: str,
    destination: str,
    requested_by: str,
) -> str:
    envelope = create_action_envelope(
        customer_id=customer_id,
        destination=destination,
        requested_by=requested_by,
    )
    checkpoint = mock_osuite_checkpoint(envelope)

    if checkpoint["decision"] == "approved":
        result = perform_customer_export(
            customer_id=customer_id,
            destination=destination,
        )
        status = "completed"
    elif checkpoint["decision"] == "requires_approval":
        result = {"next_step": "Create an OSuite approval lease for this action_hash."}
        status = "pending_approval"
    else:
        result = {"side_effect": "not_executed"}
        status = "blocked"

    return json.dumps(
        {
            "status": status,
            "decision": checkpoint["decision"],
            "reason": checkpoint["reason"],
            "action_hash": envelope["action_hash"],
            "result": result,
        },
        indent=2,
    )


def main() -> None:
    for destination in [
        "ops@example.com",
        "risk@review.example",
        "unknown@external.test",
    ]:
        print(
            guarded_customer_export(
                customer_id="cust_123",
                destination=destination,
                requested_by="agent_session_42",
            )
        )


if __name__ == "__main__":
    main()
