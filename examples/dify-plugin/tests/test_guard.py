"""Offline contract tests. Exercise SDK JSON messages and the HTTP boundary."""

import io
import json
import unittest
import urllib.error
import urllib.request
from types import SimpleNamespace
from unittest.mock import patch

from tools.check_if_approved import CheckIfApprovedTool as Check
from tools.osuite_client import OsuiteClient, OsuiteClientError
from tools.record_final_outcome import RecordFinalOutcomeTool as Record
from tools.review_planned_work import ReviewPlannedWorkTool as Review
from tools.summarize_runtime_exposure import SummarizeRuntimeExposureTool as Exposure

ACTION = {"action_id": "a", "status": "running", "org_id": "workspace"}
DIRECT = {"action": ACTION, "decision": {"decision": "allow"}}
DUAL = {"decision": "require_dual_approval"}
APPROVED = {"state": "approved", "required_approvals": 2, "approvals_granted": 2}
REVOKED = {"decision": "block", "authorized": False, "code": "AGENT_IDENTITY_REVOKED"}
CREDENTIALS = {"osuite_api_key": "fixture", "osuite_base_url": "https://example.invalid"}


class Contract(unittest.TestCase):
    def invoke(self, cls, *responses, session="s"):
        self.sent = []
        replies = iter(responses)

        def send(opener, request, *args, **kwargs):
            self.sent.append(request)
            status, data = next(replies)
            if not status:
                raise urllib.error.URLError("unavailable")
            raw = data if isinstance(data, bytes) else json.dumps(data).encode()
            if not 200 <= status < 300:
                raise urllib.error.HTTPError(request.full_url, status, "fixture", {}, io.BytesIO(raw))
            reply = io.BytesIO(raw)
            reply.status = status
            return reply

        with patch.object(urllib.request.OpenerDirector, "open", send):
            tool = cls(SimpleNamespace(credentials=CREDENTIALS), None)
            messages = list(
                tool._invoke(
                    {
                        "action_id": "a",
                        "runtime_session_id": session,
                        "outcome": "completed",
                        "goal": "test",
                        "proposed_action": "draft",
                    }
                )
            )
        self.assertEqual(len(messages), 1)
        return messages[0].message.json_object

    def gate(self, item, reason=None, pending=False):
        self.assertIs(item.get("approved"), not reason)
        self.assertIs(item.get("may_continue"), not reason)
        self.assertIs(item.get("approval_required"), pending)
        self.assertIs(item.get("denied"), reason == "denied")
        if reason:
            self.assertEqual(item["stop_reason"], reason)
            self.assertTrue(item["stop_detail"])
            self.assertNotRegex(item["user_message"].lower(), "allowed|may proceed")
            self.assertNotEqual(item.get("decision"), "allow")
        else:
            self.assertIn("may proceed", item["user_message"])

    def test_patch_ok(self):
        result = self.invoke(
            Record, (200, {"action": dict(ACTION, status="completed", runtime_session_id="s")}), (200, {})
        )
        self.assertTrue(result["outcome_recorded"])
        self.assertTrue(result["session_closed"])

    def test_session_from_envelope(self):
        stored = dict(ACTION, status="completed", action_envelope={"runtime_session_id": "dify_s"})
        result = self.invoke(Record, (200, {"action": stored, "runtime_session": None}), (200, {}))
        self.assertTrue(result["session_closed"])
        self.assertEqual(result["runtime_session_id"], "dify_s")
        self.assertTrue(self.sent[1].full_url.endswith("/api/runtime-sessions/dify_s"))

    def test_close_failed(self):
        result = self.invoke(Record, (200, {"action": dict(ACTION, runtime_session_id="s")}), (403, {}))
        self.assertTrue(result["outcome_recorded"])
        self.assertFalse(result["session_closed"])
        self.assertFalse(result["ok"])
        self.assertEqual(result["stop_reason"], "forbidden")

    def test_event_rejected(self):
        result = self.invoke(Review, (403, {}), (201, DIRECT), (200, {}))
        self.assertEqual(len(self.sent), 1)
        self.gate(result, "forbidden")

    def test_final_event_failure_stops(self):
        result = self.invoke(Review, (200, {}), (201, DIRECT), (500, {}))
        self.gate(result, "osuite_error")

    def test_invalid_json_constant(self):
        result = self.invoke(
            Check,
            (
                200,
                b'{"action":{"action_id":"a","status":"running","value":NaN},"decision":{"decision":"allow"}}',
            ),
        )
        self.gate(result, "osuite_error")

    def test_no_session(self):
        result = self.invoke(Record, (200, {"action": dict(ACTION, status="completed")}))
        self.assertTrue(result["outcome_recorded"])
        self.assertFalse(result["session_closed"])
        self.assertEqual(len(self.sent), 1)

    def test_session_rejected(self):
        result = self.invoke(Review, (401, REVOKED), session="")
        self.assertFalse(result["ok"])
        self.gate(result, "identity_revoked")

    def test_ping_rejected(self):
        with (
            patch.object(
                urllib.request.OpenerDirector,
                "open",
                side_effect=urllib.error.HTTPError("https://example.invalid", 403, "", {}, io.BytesIO(b"{}")),
            ),
            self.assertRaises(OsuiteClientError),
        ):
            OsuiteClient(CREDENTIALS).ping()

    def test_top_level_allow(self):
        item = self.invoke(Review, (200, {}), (201, dict(DIRECT, decision="allow")), (200, {}))
        self.gate(item, "unknown_status")

    def test_version(self):
        self.invoke(Review, (200, {}), (200, {}), (201, DIRECT), (200, {}), session="")
        self.assertEqual(self.sent[0].get_header("User-agent"), "OSuite-Dify-Plugin/0.1.1")
        self.assertEqual(json.loads(self.sent[0].data)["client_version"], "marketplace-plugin-0.1.1")


def decision_test(cls, data, reason=None, pending=False):
    def run(self):
        if cls is Review:
            item = self.invoke(cls, (200, {}), (201, data), (200, {}))
            event = json.loads(self.sent[-1].data)["event_type"]
            self.assertEqual(
                event, "tool_requires_approval" if pending else "tool_blocked" if reason else "tool_allowed"
            )
        else:
            reply = data.copy()
            decision = reply.pop("decision", {}).get("decision")
            reply["action"] = dict(
                data["action"],
                policy_snapshot={**data["action"].get("policy_snapshot", {}), "effective_decision": decision},
            )
            item = self.invoke(cls, (200, reply))
        self.gate(item, reason, pending)

    return run


CASES = {
    "direct": (DIRECT,),
    "single_approved": (
        {
            "action": ACTION,
            "decision": {"decision": "require_approval"},
            "approval": {
                "state": "approved",
                "required_approvals": 1,
                "approvals_granted": 1,
                "expires_at": "2099-04-01T00:00:00Z",
            },
        },
    ),
    "simulation_mode": (
        {"action": ACTION, "decision": DUAL, "approval": dict(APPROVED, mode="simulate")},
        "simulated",
        True,
    ),
    "simulated_action": (
        {"action": dict(ACTION, approval_decision="simulate"), "decision": DUAL, "approval": APPROVED},
        "simulated",
        True,
    ),
    "stale_quorum": (
        dict(DIRECT, action=dict(ACTION, policy_snapshot={"required_approval_count": 2})),
        "pending_approval",
        True,
    ),
    "contradictory_votes": (
        {
            "action": ACTION,
            "decision": DUAL,
            "approval": dict(APPROVED, required_approvals=1, approvals_granted=1),
        },
        "awaiting_more_approvals",
        True,
    ),
    "malformed_count": (
        {"action": ACTION, "decision": DUAL, "approval": dict(APPROVED, approvals_granted="2")},
        "unknown_status",
    ),
    "unknown_decision": (
        {"action": dict(ACTION, approval_decision="other"), "decision": DUAL, "approval": APPROVED},
        "unknown_status",
    ),
    "terminal_votes": (
        {"action": dict(ACTION, status="completed"), "decision": DUAL, "approval": APPROVED},
        "already_completed",
    ),
    "expiry_timezone": (
        {"action": ACTION, "decision": DUAL, "approval": dict(APPROVED, expires_at="2099-04-01T00:00:00")},
        "unknown_status",
    ),
    "single_pending": (
        {
            "action": dict(ACTION, status="pending_approval"),
            "decision": {"decision": "require_approval"},
            "approval": {"state": "pending"},
        },
        "pending_approval",
        True,
    ),
    "first_vote": (
        {
            "action": dict(ACTION, status="pending_approval"),
            "decision": DUAL,
            "approval": dict(APPROVED, state="pending", approvals_granted=1),
        },
        "awaiting_more_approvals",
        True,
    ),
    "insufficient": (
        {"action": ACTION, "decision": DUAL, "approval": dict(APPROVED, approvals_granted=1)},
        "awaiting_more_approvals",
        True,
    ),
    "second_vote": ({"action": ACTION, "decision": DUAL, "approval": APPROVED},),
    "missing_counts": (
        {"action": ACTION, "decision": DUAL, "approval": {"state": "approved"}},
        "unknown_status",
    ),
    "denial": (
        {"action": dict(ACTION, status="failed"), "decision": DUAL, "approval": {"state": "denied"}},
        "denied",
    ),
    "expiry": (
        {"action": ACTION, "decision": DUAL, "approval": dict(APPROVED, expires_at="2000-01-01T00:00:00Z")},
        "expired",
    ),
    "bad_expiry": (
        {"action": ACTION, "decision": DUAL, "approval": dict(APPROVED, expires_at="bad")},
        "unknown_status",
    ),
    "simulate_first": (
        {"action": dict(ACTION, status="pending"), "decision": {"decision": "simulate_first"}},
        "simulated",
        True,
    ),
    "simulate": (
        {"action": ACTION, "decision": DUAL, "approval": dict(APPROVED, simulate=True)},
        "simulated",
        True,
    ),
    "unknown_state": (dict(DIRECT, approval={"state": "other"}), "unknown_status"),
    "no_decision": ({"action": ACTION}, "unknown_status"),
    "unknown_policy": ({"action": ACTION, "decision": {"decision": "new"}}, "unknown_status"),
    "block": ({"action": ACTION, "decision": {"decision": "block"}}, "blocked"),
}
for status in ("expired", "cancelled", "completed", "blocked", "failed", "denied", "unexpected", None):
    reason = {None: "unknown_status", "completed": "already_completed", "unexpected": "unknown_status"}.get(
        status, status
    )
    CASES[f"status_{status}"] = (dict(DIRECT, action=dict(ACTION, status=status)), reason)
for name, case in CASES.items():
    for tool in (Check, Review):
        setattr(Contract, f"test_{tool.__name__}_{name}", decision_test(tool, *case))


def error_test(status, body, reason, tool=Check):
    def run(self):
        replies = [(status, body)]
        if tool is Review:
            replies = [(200, {}), *replies, (200, {})]
        item = self.invoke(tool, *replies)
        self.assertIs(item.get("ok"), False)
        self.gate(item, reason)
        if isinstance(body, dict) and "code" in body:
            self.assertEqual(item["code"], body["code"])
        if tool is Record:
            self.assertIs(item.get("outcome_recorded"), False)
            self.assertIs(item.get("session_closed"), False)

    return run


for name, case in {
    "p1": (401, REVOKED, "identity_revoked", Review),
    "workspace": (401, {"code": "WORKSPACE_AUTH_REQUIRED"}, "auth_failed"),
    "forbidden": (403, DIRECT, "forbidden"),
    "not_found": (404, {}, "not_found"),
    "server": (500, b"unavailable", "osuite_error"),
    "redirect": (302, DIRECT, "osuite_error"),
    "network": (0, None, "osuite_error"),
    "json": (200, b"{", "osuite_error"),
    "missing": (200, {}, "osuite_error"),
    "missing_review": (201, {"decision": {"decision": "allow"}}, "osuite_error", Review),
    "different_action": (200, dict(DIRECT, action=dict(ACTION, action_id="other")), "not_found"),
    "different_org": (200, dict(DIRECT, org_id="other"), "forbidden"),
    "exposure": (403, {}, "forbidden", Exposure),
    "policy_403": (
        403,
        {"action": dict(ACTION, status="blocked"), "decision": {"decision": "block"}},
        "blocked",
        Review,
    ),
    "patch_missing_action": (200, {}, "osuite_error", Record),
    "patch_server": (500, {}, "osuite_error", Record),
    "patch": (403, {}, "forbidden", Record),
}.items():
    setattr(Contract, f"test_error_{name}", error_test(*case))
