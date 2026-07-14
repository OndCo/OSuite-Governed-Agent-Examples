"""
OpenAI Agents SDK governed tool example.

This file is intentionally small. It shows where action-bound governance belongs:
inside the tool wrapper, before the business operation executes.
"""

import hashlib
import json
from datetime import datetime, timedelta, timezone

try:
    from agents import Agent, Runner, function_tool
except ImportError as exc:
    raise SystemExit(
        "Install the OpenAI Agents SDK first: pip install openai-agents"
    ) from exc


def stable_hash(payload: dict) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def create_envelope(summary: str) -> dict:
    envelope = {
        "schema_version": "osuite.action_envelope.v1",
        "actor": {"id": "agent:openai-agents-sdk", "type": "agent"},
        "runtime": {"id": "runtime:openai-agents-sdk", "family": "openai-agents-sdk"},
        "action": {
            "kind": "message.draft",
            "goal": "Draft an external customer message",
            "targets": [{"type": "message", "value": "customer_draft"}],
            "effects": ["external_communication"],
            "summary": summary,
        },
        "policy": {"profile": "customer_comms", "version": "2026-07-14"},
    }
    envelope["action_hash"] = stable_hash(envelope)
    return envelope


def local_review(envelope: dict) -> dict:
    return {
        "decision": "requires_approval",
        "reason": "External communication should be reviewed before send.",
        "reviewer": {"id": "system:mock-reviewer", "type": "system"},
        "action_hash": envelope["action_hash"],
    }


@function_tool
def draft_customer_message(summary: str) -> str:
    envelope = create_envelope(summary)
    decision = local_review(envelope)

    if decision["decision"] != "approved":
        return json.dumps(
            {
                "status": "not_executed",
                "reason": decision["reason"],
                "action_hash": envelope["action_hash"],
                "next_step": "Send this action envelope to an approval queue or OSuite Studio.",
            },
            indent=2,
        )

    lease = {
        "schema_version": "osuite.approval_lease.v1",
        "action_hash": envelope["action_hash"],
        "decision": "approved",
        "issued_at": datetime.now(timezone.utc).isoformat(),
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
    }

    return json.dumps({"status": "draft_created", "lease": lease}, indent=2)


agent = Agent(
    name="Governed Message Agent",
    instructions="Use the governed tool for any customer-facing message.",
    tools=[draft_customer_message],
)


if __name__ == "__main__":
    result = Runner.run_sync(agent, "Draft a short follow-up note for a customer pilot.")
    print(result.final_output)
