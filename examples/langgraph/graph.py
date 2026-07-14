"""
LangGraph-style governed action checkpoint.

This example keeps the governance object explicit so the approval is bound to
the action envelope, not to a free-form human-readable prompt.
"""

import hashlib
import json
from typing import TypedDict

try:
    from langgraph.graph import END, StateGraph
except ImportError as exc:
    raise SystemExit("Install LangGraph first: pip install langgraph") from exc


class State(TypedDict, total=False):
    command: str
    envelope: dict
    decision: str
    outcome: dict


def stable_hash(payload: dict) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def plan_action(state: State) -> State:
    command = state.get("command", "git push origin main")
    envelope = {
        "schema_version": "osuite.action_envelope.v1",
        "actor": {"id": "agent:langgraph", "type": "agent"},
        "runtime": {"id": "runtime:langgraph", "family": "langgraph"},
        "action": {
            "kind": "source_control.push",
            "goal": "Publish reviewed changes",
            "command": command,
            "targets": [{"type": "git.remote", "value": "origin/main"}],
            "effects": ["code_publication"],
        },
        "policy": {"profile": "deployment_protected", "version": "2026-07-14"},
    }
    envelope["action_hash"] = stable_hash(envelope)
    return {"command": command, "envelope": envelope}


def governance_checkpoint(state: State) -> State:
    envelope = state["envelope"]
    # Replace this local decision with LangGraph interrupt() or OSuite review.
    decision = "requires_approval" if "code_publication" in envelope["action"]["effects"] else "approved"
    return {**state, "decision": decision}


def execute_or_stop(state: State) -> State:
    if state["decision"] != "approved":
        return {
            **state,
            "outcome": {
                "status": "not_executed",
                "reason": "Approval lease required before execution.",
                "action_hash": state["envelope"]["action_hash"],
            },
        }

    return {
        **state,
        "outcome": {
            "status": "completed",
            "summary": "Command would execute here after lease verification.",
            "action_hash": state["envelope"]["action_hash"],
        },
    }


builder = StateGraph(State)
builder.add_node("plan_action", plan_action)
builder.add_node("governance_checkpoint", governance_checkpoint)
builder.add_node("execute_or_stop", execute_or_stop)
builder.set_entry_point("plan_action")
builder.add_edge("plan_action", "governance_checkpoint")
builder.add_edge("governance_checkpoint", "execute_or_stop")
builder.add_edge("execute_or_stop", END)


if __name__ == "__main__":
    graph = builder.compile()
    print(json.dumps(graph.invoke({"command": "git push origin main"}), indent=2))
