import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any

from tools.decision import (
    OsuiteClientError,
    as_dict,
    evaluate_action,
    matching_action,
    validate_response,
)

DEFAULT_BASE_URL = "https://studio.osuite.ai"
MAX_SUMMARY_CHARS = 3800
VERSION = "0.1.1"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _reject_constant(_value: str) -> None:
    raise ValueError("Invalid JSON number")


def _clean_string(value: Any, fallback: str = "") -> str:
    text = str(value or "").strip()
    return text or fallback


def _clean_base_url(value: Any) -> str:
    base_url = _clean_string(value, DEFAULT_BASE_URL).rstrip("/")
    try:
        parsed = urllib.parse.urlparse(base_url)
    except ValueError as exc:
        raise OsuiteClientError("Invalid OSuite Base URL.") from exc
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        raise OsuiteClientError("OSuite Base URL must be an absolute HTTP(S) URL.")
    return base_url


def _coerce_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def _coerce_int(value: Any, default: int = 0, minimum: int = 0, maximum: int = 100) -> int:
    try:
        number = int(float(value))
    except (TypeError, ValueError, OverflowError):
        number = default
    return max(minimum, min(maximum, number))


def _split_csv(value: Any, fallback: list[str] | None = None) -> list[str]:
    if isinstance(value, list):
        values = [str(item).strip() for item in value if str(item).strip()]
    else:
        values = [part.strip() for part in str(value or "").split(",") if part.strip()]
    return values or list(fallback or [])


def _safe_json(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    text = str(value or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"raw": text[:1000]}


def _compact_json(value: Any, max_chars: int = MAX_SUMMARY_CHARS) -> str:
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 120] + json.dumps(
        {
            "_truncated": True,
            "_original_chars": len(text),
        },
        separators=(",", ":"),
    )


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class OsuiteClient:
    def __init__(self, credentials: dict[str, Any]):
        self.credentials = credentials or {}
        self.base_url = _clean_base_url(self.credentials.get("osuite_base_url"))
        self.api_key = _clean_string(self.credentials.get("osuite_api_key"))
        if not self.api_key:
            raise OsuiteClientError("OSuite API Key is required.")
        self.agent_id = _clean_string(
            self.credentials.get("default_agent_id"),
            "dify-governed-workflow",
        )
        self.agent_name = _clean_string(
            self.credentials.get("default_agent_name"),
            "Dify governed workflow",
        )
        self.policy_profile_id = _clean_string(self.credentials.get("policy_profile_id"))

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        payload = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=payload,
            method=method,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "User-Agent": f"OSuite-Dify-Plugin/{VERSION}",
                "x-api-key": self.api_key,
            },
        )
        try:
            try:
                response = urllib.request.build_opener(NoRedirect()).open(request, timeout=60)
            except urllib.error.HTTPError as exc:
                response = exc
            with response:
                status = response.status
                raw = response.read()
            try:
                data = json.loads(raw, parse_constant=_reject_constant) if raw or status != 204 else {}
            except (ValueError, UnicodeError, RecursionError):
                data = None
            if not isinstance(data, dict):
                if 200 <= status < 300:
                    raise OsuiteClientError(status=status)
                data = {}
            return validate_response({**data, "_http_status": status})
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise OsuiteClientError() from exc

    def ping(self) -> dict[str, Any]:
        return self.request("POST", "/api/setup/ping", {})

    def create_runtime_session(self, parameters: dict[str, Any]) -> str:
        runtime_session_id = _clean_string(parameters.get("runtime_session_id")) or f"dify_{uuid.uuid4()}"
        payload = {
            "runtime_session_id": runtime_session_id,
            "agent_id": _clean_string(parameters.get("agent_id"), self.agent_id),
            "runtime_adapter_id": "dify-marketplace-plugin",
            "runtime_family": "workflow_tool",
            "adapter_mode": "plugin",
            "client_name": "Dify",
            "client_version": f"marketplace-plugin-{VERSION}",
            "governance_posture": "managed",
            "signature_mode": "connector-declared",
            "install_channel": "dify_marketplace",
            "settings_scope": "workspace",
            "metadata": {
                "source": "dify_marketplace_plugin",
                "dify_workflow_id": _clean_string(parameters.get("workflow_id")),
                "dify_node_id": _clean_string(parameters.get("node_id")),
            },
        }
        result = self.request("POST", "/api/runtime-sessions", payload)
        session = as_dict(result.get("runtime_session")) or as_dict(result.get("session"))
        return _clean_string(session.get("runtime_session_id"), runtime_session_id)

    def append_session_event(self, runtime_session_id: str, event_type: str, payload: dict[str, Any]) -> None:
        if not runtime_session_id:
            return
        self.request(
            "POST",
            f"/api/runtime-sessions/{urllib.parse.quote(runtime_session_id, safe='')}/events",
            {
                "event_type": event_type,
                "tool_name": payload.get("tool_name"),
                "tool_use_id": payload.get("tool_use_id"),
                "action_id": payload.get("action_id"),
                "payload": payload,
            },
        )

    def review_planned_work(self, parameters: dict[str, Any]) -> dict[str, Any]:
        runtime_session_id = _clean_string(parameters.get("runtime_session_id"))
        if not runtime_session_id:
            runtime_session_id = self.create_runtime_session(parameters)

        action_id = _clean_string(parameters.get("action_id")) or f"act_{uuid.uuid4()}"
        tool_use_id = _clean_string(parameters.get("tool_use_id")) or f"dify_tool_{uuid.uuid4().hex[:16]}"
        goal = _clean_string(parameters.get("goal"), "Governed Dify workflow action")
        proposed_action = _clean_string(parameters.get("proposed_action"), goal)
        action_kind = _clean_string(parameters.get("action_kind"), "workflow")
        risk_level = _coerce_int(parameters.get("risk_level"), 25)
        systems_touched = _split_csv(parameters.get("systems_touched"), ["dify"])
        reversible = _coerce_bool(parameters.get("reversible"), False)
        tool_input = _safe_json(parameters.get("tool_input"))
        decision_context = _clean_string(parameters.get("decision_context"))
        policy_profile_id = _clean_string(parameters.get("policy_profile_id"), self.policy_profile_id)

        self.append_session_event(
            runtime_session_id,
            "tool_preflight",
            {
                "tool_name": proposed_action,
                "tool_use_id": tool_use_id,
                "declared_goal": goal,
            },
        )

        input_summary = {
            "runtime": "dify",
            "capture_mode": "connector_declared",
            "decision_capture": "osuite_preflight",
            "workflow_id": _clean_string(parameters.get("workflow_id")),
            "node_id": _clean_string(parameters.get("node_id")),
            "proposed_action": proposed_action,
            "decision_context": decision_context,
            "tool_input": tool_input,
        }
        payload = {
            "action_id": action_id,
            "agent_id": _clean_string(parameters.get("agent_id"), self.agent_id),
            "agent_name": _clean_string(parameters.get("agent_name"), self.agent_name),
            "action_type": f"dify.{action_kind}",
            "declared_goal": goal,
            "reasoning": decision_context[:4000] if decision_context else "",
            "trigger": f"dify:review_planned_work:{action_kind}",
            "systems_touched": systems_touched,
            "input_summary": _compact_json(input_summary),
            "risk_score": risk_level,
            "reversible": reversible,
            "runtime_family": "workflow_tool",
            "runtime_type": "dify",
            "adapter_mode": "plugin",
            "runtime_session_id": runtime_session_id,
            "tool_use_id": tool_use_id,
            "policy_binding_source": "dify_plugin_explicit" if policy_profile_id else "dify_plugin_default",
            "governance_stage_receipts": [
                {
                    "stage": "dify_plugin_preflight",
                    "status": "submitted",
                    "timestamp": _now_iso(),
                }
            ],
        }
        if policy_profile_id:
            payload["policy_profile_id"] = policy_profile_id

        result = self.request("POST", "/api/actions", payload)
        summary = evaluate_action(self.base_url, result, action_id, review=True)
        event = (
            "tool_allowed"
            if summary["may_continue"]
            else ("tool_requires_approval" if summary["approval_required"] else "tool_blocked")
        )
        self.append_session_event(
            runtime_session_id,
            event,
            {
                "action_id": summary["action_id"],
                "tool_name": proposed_action,
                "tool_use_id": tool_use_id,
                "decision": summary["decision"],
                "status": summary["status"],
            },
        )
        risk = as_dict(as_dict(result.get("contracts")).get("risk_result"))
        return {
            **summary,
            "runtime_session_id": runtime_session_id,
            "risk_score": risk.get("risk_score", risk_level),
            "policy_reason": as_dict(result.get("decision")).get("reason") or "",
        }

    def check_if_approved(self, action_id: str) -> dict[str, Any]:
        action_id = _clean_string(action_id)
        if not action_id:
            raise OsuiteClientError("action_id is required.")
        result = self.request("GET", f"/api/actions/{urllib.parse.quote(action_id, safe='')}")
        return evaluate_action(self.base_url, result, action_id)

    def record_final_outcome(self, parameters: dict[str, Any]) -> dict[str, Any]:
        action_id = _clean_string(parameters.get("action_id"))
        if not action_id:
            raise OsuiteClientError("action_id is required.")
        outcome = _clean_string(parameters.get("outcome"), "completed").lower()
        status = {
            "complete": "completed",
            "completed": "completed",
            "succeeded": "completed",
            "success": "completed",
            "failed": "failed",
            "error": "failed",
            "cancelled": "cancelled",
            "canceled": "cancelled",
            "stopped": "cancelled",
        }.get(outcome, outcome)
        payload = {
            "status": status,
            "output_summary": _clean_string(parameters.get("summary"))[:4000],
            "error_message": _clean_string(parameters.get("error_message"))[:4000],
            "side_effects": _split_csv(parameters.get("side_effects")),
            "artifacts_created": _split_csv(parameters.get("artifacts_created")),
            "timestamp_end": _now_iso(),
        }
        result = self.request("PATCH", f"/api/actions/{urllib.parse.quote(action_id, safe='')}", payload)
        action = matching_action(result, action_id)
        runtime = as_dict(result.get("runtime_session"))
        session = as_dict(runtime.get("session")) or runtime
        # Studio keeps the session of a stored action in its envelope.
        runtime_session_id = next(
            filter(
                None,
                (
                    _clean_string(source.get("runtime_session_id"))
                    for source in (action, as_dict(action.get("action_envelope")), session)
                ),
            ),
            "",
        )
        summary = {
            "ok": True,
            "action_id": action_id,
            "status": action.get("status") or status,
            "outcome_recorded": True,
            "session_closed": False,
            "runtime_session_id": runtime_session_id,
            "replay_url": f"{self.base_url}/replay/{urllib.parse.quote(action_id, safe='')}",
        }
        if runtime_session_id:
            try:
                self.request(
                    "PATCH",
                    f"/api/runtime-sessions/{urllib.parse.quote(runtime_session_id, safe='')}",
                    {
                        "status": "completed",
                        "ended_at": _now_iso(),
                    },
                )
                summary["session_closed"] = True
            except OsuiteClientError as exc:
                return {**summary, **exc.result, "session_error": str(exc)}
        return summary

    def summarize_runtime_exposure(self) -> dict[str, Any]:
        result = self.request("GET", "/api/runtime-security/overview")
        overview = as_dict(result.get("runtime_security_overview"))
        runtime_management = as_dict(overview.get("runtime_exposure_management"))
        readiness = as_dict(overview.get("readiness_score"))
        topology = as_dict(as_dict(overview.get("runtime_map")).get("topology"))
        backlog = runtime_management.get("exposure_backlog") or []
        blast_radius = as_dict(overview.get("blast_radius"))
        if not isinstance(backlog, list) or not isinstance(blast_radius.get("top_agents") or [], list):
            raise OsuiteClientError()
        return {
            "status": overview.get("status") or runtime_management.get("status") or "unknown",
            "readiness_score": readiness.get("value", 0),
            "readiness_label": readiness.get("label", ""),
            "exposure_score": runtime_management.get("exposure_score", 0),
            "agent_count": topology.get("agent_count", 0),
            "runtime_adapter_count": topology.get("adapter_count", 0),
            "recent_session_count": topology.get("session_count", 0),
            "unverified_runtime_count": topology.get("unbound_agent_count", 0),
            "top_blast_radius_agents": (blast_radius.get("top_agents") or [])[:3],
            "exposure_backlog": backlog[:5],
        }
