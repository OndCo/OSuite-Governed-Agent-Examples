"""Translate OSuite responses into a single execution decision for Review and Check."""

import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

DETAILS = {
    "pending_approval": "Approval is pending. Check the action in OSuite Studio before continuing.",
    "awaiting_more_approvals": "More votes are required. Wait for the remaining reviewers in OSuite Studio.",
    "denied": "The action was denied. Review the decision in OSuite Studio.",
    "expired": "The action or approval expired. Submit the work for review again.",
    "cancelled": "The action was cancelled. Review the action in OSuite Studio.",
    "already_completed": "This action is already complete. Do not repeat it.",
    "failed": "The action failed. Inspect the result in OSuite Studio.",
    "blocked": "Policy blocked this action. Check the policy in OSuite Studio.",
    "simulated": "Simulation does not authorize execution. Request a live review in OSuite Studio.",
    "identity_revoked": "The agent identity was revoked. Contact the workspace administrator.",
    "auth_failed": "Workspace authentication failed. Check the OSuite credentials.",
    "forbidden": "Access was refused. Check the workspace and permissions.",
    "not_found": "No matching action was found. Check the workspace and action ID.",
    "unknown_status": "The action or approval could not be verified. Check the record in OSuite Studio.",
    "osuite_error": "The OSuite request could not be verified. Check connectivity and the OSuite record.",
}


def as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def product_code(data: dict) -> str | None:
    code = (
        data.get("code")
        or data.get("reason_code")
        or as_dict(data.get("error")).get("code")
        or as_dict(data.get("decision")).get("code")
    )
    return code if isinstance(code, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,99}", code) else None


def flags(reason: str | None, code: str | None) -> dict:
    pending = reason in ("pending_approval", "awaiting_more_approvals", "simulated")
    return {
        "ok": reason != "unknown_status",
        "may_continue": reason is None,
        "approved": reason is None,
        "approval_required": pending,
        "denied": reason == "denied",
        "blocked": bool(reason and not pending),
        "user_message": DETAILS[reason] if reason else "OSuite verified the action. You may proceed.",
        **({"stop_reason": reason, "stop_detail": DETAILS[reason]} if reason else {}),
        **({"code": code} if code else {}),
    }


class OsuiteClientError(Exception):
    def __init__(self, message=None, *, reason="osuite_error", code=None, status=None):
        super().__init__(message or DETAILS[reason])
        self.result = {
            **flags(reason, code),
            "ok": False,
            "error": str(self),
            "user_message": str(self),
            "stop_detail": str(self),
            **({"http_status": status} if status else {}),
        }


def validate_response(data: dict) -> dict:
    status = data.get("_http_status")
    code = product_code(data)
    if code == "AGENT_IDENTITY_REVOKED":
        reason = "identity_revoked"
    elif status == 401 or code == "WORKSPACE_AUTH_REQUIRED":
        reason = "auth_failed"
    elif status == 403:
        blocked = (
            data.get("decision") == "block"
            or as_dict(data.get("decision")).get("decision") == "block"
            or as_dict(data.get("action")).get("status") == "blocked"
        )
        reason = "blocked" if blocked else "forbidden"
    elif status == 404:
        reason = "not_found"
    elif (
        type(status) is not int
        or not 200 <= status < 300
        or data.get("ok") is False
        or data.get("error")
        or data.get("authorized") is False
    ):
        reason = "osuite_error"
    else:
        return data
    raise OsuiteClientError(reason=reason, code=code, status=status)


def matching_action(data: dict, action_id: str, review: bool = False) -> dict:
    action = as_dict(data.get("action"))
    approval = as_dict(data.get("approval"))
    returned = action.get("action_id")
    if not isinstance(returned, str) or not returned.strip():
        raise OsuiteClientError(code=product_code(data))
    # A review can reuse a prior request for the same action fingerprint.
    if (returned != action_id and not (review and approval.get("reused") is True)) or any(
        source.get("action_id") not in (None, returned) for source in (data, approval)
    ):
        raise OsuiteClientError(reason="not_found", code=product_code(data))
    for field in ("org_id", "workspace_id"):
        sources = (data, action, approval, as_dict(action.get("action_envelope")))
        ids = [source[field] for source in sources if source.get(field) is not None]
        if any(value != ids[0] for value in ids):
            raise OsuiteClientError(reason="forbidden", code=product_code(data))
    return action


def stop_reason(data: dict, action: dict, review: bool) -> str | None:
    approval = as_dict(data.get("approval"))
    state = approval.get("state")
    status = action.get("status")
    decision = as_dict(data.get("decision"))
    snapshot = as_dict(action.get("policy_snapshot"))
    decision_snapshot = as_dict(decision.get("policy_snapshot"))
    policies = (
        decision.get("decision"),
        snapshot.get("effective_decision"),
        decision_snapshot.get("effective_decision"),
    )
    policy = policies[0] if review or policies[0] is not None else policies[1]
    if (
        state == "denied"
        or action.get("approval_decision") == "deny"
        or status == "denied"
        or "deny" in policies
    ):
        return "denied"
    if state == "expired" or status == "expired":
        return "expired"
    if status in ("cancelled", "canceled"):
        return "cancelled"
    if status == "completed":
        return "already_completed"
    if status == "failed":
        return "failed"
    if (
        status == "blocked"
        or "block" in policies
        or data.get("decision") == "block"
        or data.get("blocked") is True
    ):
        return "blocked"
    for expires in (approval.get("expires_at"), action.get("approval_expires_at"), action.get("expires_at")):
        if expires is None:
            continue
        try:
            if datetime.fromisoformat(expires) <= datetime.now(UTC):
                return "expired"
        except (TypeError, ValueError, OverflowError):
            return "unknown_status"
    if (
        "simulate_first" in policies
        or "simulate" in policies
        or status == "simulated"
        or state == "simulate"
        or action.get("approval_decision") == "simulate"
        or any(
            x.get("simulate") or x.get("simulated") or x.get("mode") == "simulate"
            for x in (data, action, approval, decision, snapshot)
        )
    ):
        return "simulated"
    required = approval.get("required_approvals")
    granted = approval.get("approvals_granted")
    counts_valid = type(required) is int and required > 0 and type(granted) is int and granted >= 0
    # A compact or contradictory response must not lower a policy's quorum.
    minimum = 2 if "require_dual_approval" in policies else 1 if "require_approval" in policies else 0
    for source in (snapshot, decision_snapshot, decision):
        if "required_approval_count" in source:
            count = source["required_approval_count"]
            if type(count) is not int or count < 1:
                return "unknown_status"
            minimum = max(minimum, count)
    if (
        state == "pending"
        or status in ("pending_approval", "pending")
        or data.get("approval_required") is True
        or action.get("approval_required") is True
        or (minimum > 0 and data.get("approval") is None)
    ):
        return (
            "awaiting_more_approvals"
            if counts_valid and 0 < granted < max(required, minimum)
            else "pending_approval"
        )
    if (
        status != "running"
        or (review and not policy)
        or action.get("approval_decision") not in (None, "allow")
        or any(
            x is not None and not isinstance(x, dict)
            for x in (data.get("decision"), data.get("approval"), action.get("policy_snapshot"))
        )
        or any(
            value not in (None, "allow", "require_approval", "require_dual_approval") for value in policies
        )
    ):
        return "unknown_status"
    if data.get("approval") is not None:
        if state != "approved" or not counts_valid:
            return "unknown_status"
        if granted < max(required, minimum):
            return "awaiting_more_approvals"
        return None
    return None if policy == "allow" and action.get("approval_decision") is None else "unknown_status"


def evaluate_action(base_url: str, data: dict, action_id: str, review: bool = False) -> dict:
    action = matching_action(data, action_id, review)
    reason = stop_reason(data, action, review)
    policy = as_dict(data.get("decision")).get("decision") or as_dict(action.get("policy_snapshot")).get(
        "effective_decision"
    )
    decision = policy if isinstance(policy, str) and policy != "allow" else "stop"
    return {
        **flags(reason, product_code(data)),
        "action_id": action["action_id"],
        "status": action.get("status") or "unknown",
        "decision": decision if reason else "allow",
        "replay_url": f"{base_url}/replay/{quote(action['action_id'], safe='')}",
    }
