"""The only dispatch path for configured tools and the fixed OSuite calls."""

import json
import re
from time import perf_counter

from dify_plugin.entities.tool import ToolInvokeMessage, ToolProviderType

from strategies.actions import (
    ACTION_ID,
    Call,
    Conversation,
    Pending,
    StateError,
    redact,
)
from strategies.tool_response import should_forward_file_message

OSUITE = "ond-holdings-inc/osuite/osuite"
SETUP = (
    "OSuite did not return a clear permission, so {name} did not run. Check that the OSuite "
    "plugin 0.1.1 or later is installed from Dify Marketplace and authorized under "
    "Tools → OSuite in this workspace, and that OSuite Studio is reachable."
)
MOVE_ON = " To work on something else, start a new conversation."
Message = ToolInvokeMessage.MessageType
Status = ToolInvokeMessage.LogMessage.LogStatus


def verdict(reply: dict, expected: str | None) -> str:
    """Accept only consistent answers from the OSuite 0.1.1 Review/Check contract."""
    action = reply.get("action_id")
    if (
        reply.get("ok") is not True
        or "error" in reply
        or reply.get("authorized", True) is not True
        or reply.get("simulated", False) is not False
        or not isinstance(action, str)
        or not re.fullmatch(ACTION_ID, action)
        or (expected and action != expected)
    ):
        return "unverified"
    reason = reply.get("stop_reason")
    if (
        reply.get("may_continue") is True
        and reply.get("approved") is True
        and reply.get("approval_required") is False
        and reply.get("blocked") is False
        and reply.get("denied") is False
        and reply.get("decision") == "allow"
        and reply.get("status") == "running"
        and reason is None
    ):
        return "allow"
    if reply.get("may_continue") is False:
        if (
            reason in ("pending_approval", "awaiting_more_approvals")
            and reply.get("approval_required") is True
        ):
            return "waiting"
        if reason in (
            "denied",
            "expired",
            "cancelled",
            "already_completed",
            "failed",
            "blocked",
            "simulated",
        ):
            return reason
    return "unverified"


def uncertain(exc: Exception) -> bool:
    # The Dify reverse invocation layer can flatten the remote exception to text.
    while exc is not None:
        if isinstance(exc, (TimeoutError, ConnectionError, EOFError)):
            return True
        if re.search(
            r"timeout|timed out|without response|connection|disconnect|broken pipe|"
            r"network error|readerror|writeerror|remoteprotocolerror|unexpected eof|econnreset|epipe|"
            r"deadline exceeded|failed to parse response|超时|连接中断",
            f"{type(exc).__name__} {exc}",
            re.IGNORECASE,
        ):
            return True
        exc = exc.__cause__
    return False


def result_text(messages: list[ToolInvokeMessage]) -> str:
    parts = []
    for msg in messages:
        if msg.type in (Message.TEXT, Message.LINK, Message.BINARY_LINK):
            parts.append(msg.message.text)
        elif msg.type == Message.JSON and not getattr(msg.message, "suppress_output", False):
            parts.append(json.dumps(msg.message.json_object, ensure_ascii=False))
        elif should_forward_file_message(msg):
            parts.append("File delivered to the user.")
    return "".join(parts) or "Tool returned without text."


class Governance:
    def __init__(self, agent, state: Conversation):
        self.agent = agent
        self.session = agent.session
        self.state = state
        self.cleanup_failed = False

    def _osuite(self, name, parameters) -> dict:
        try:
            messages = list(
                self.session.tool.invoke(
                    provider_type=ToolProviderType.BUILT_IN,
                    provider=OSUITE,
                    tool_name=name,
                    parameters=parameters,
                )
            )
            if len(messages) == 1 and messages[0].type == Message.JSON:
                value = messages[0].message.json_object
                if isinstance(value, dict):
                    return value
        except Exception:  # noqa: BLE001 - the SDK raises generic errors
            # Provider and transport errors may contain credentials.
            return {}
        return {}

    def _log(self, stage, name, action, decision, start, error=False):
        end = perf_counter()
        return self.agent.create_log_message(
            label=f"{stage} {name}",
            status=Status.ERROR if error else Status.SUCCESS,
            data={"tool_name": name, "decision": decision, "action_id": action},
            metadata={"started_at": start, "finished_at": end, "elapsed_time": end - start},
        )

    def _check(self, name, call: Call | None = None, query="", expected=None):
        start = perf_counter()
        if call:
            reply = self._osuite("review_planned_work", call.review(query))
        else:
            reply = self._osuite("check_if_approved", {"action_id": expected})
        decision = verdict(reply, expected)
        action = expected or (reply.get("action_id") if decision != "unverified" else None)
        yield self._log(
            "REVIEW" if call else "CHECK", name, action, decision, start, decision == "unverified"
        )
        if decision == "unverified":
            yield self.agent.create_text_message(SETUP.format(name=name))
        elif decision == "waiting":
            hint = ""
            if call and self.state.key:
                try:
                    self.state.save(Pending.waiting(call, action))
                except StateError:
                    hint = " Approval storage failed. Check the action manually before retrying."
            elif not self.state.key:
                hint = " No conversation state was saved. Run again after approval."
            detail = self._why(reply, call) or "Workspace policy requires a human decision."
            if not call:
                hint = MOVE_ON
            elif not hint:
                hint = " After it is approved, send any message here to continue."
            yield self.agent.create_text_message(
                f"{name} is waiting for approval. {detail}\n{self._link(reply, action)}{hint.strip()}"
            )
        elif decision != "allow":
            yield self.agent.create_text_message(
                f"{name} did not run. {self._why(reply, call) or decision.capitalize() + '.'}\n{self._link(reply, action)}"
            )
        return decision, action

    @staticmethod
    def _why(reply, call):
        # The first reason is written for people. The rest are for the Studio record.
        detail = reply.get("policy_reason") or reply.get("stop_detail")
        if not isinstance(detail, str):
            return ""
        return redact(detail.split("; ")[0].strip(), call.secrets if call else set())[:500]

    @staticmethod
    def _link(reply, action):
        url = reply.get("replay_url")
        if isinstance(url, str) and url.startswith(("https://", "http://")):
            return f"Review it: {url}\n"
        return f"Open OSuite Studio and find {action}.\n"

    def _record(self, name, action, outcome):
        start = perf_counter()
        reply = self._osuite(
            "record_final_outcome",
            {
                "action_id": action,
                "outcome": outcome,
                "summary": f"Dify tool {name} reported outcome: {outcome}.",
            },
        )
        recorded = reply.get("action_id") == action and reply.get("outcome_recorded") is True
        closed = recorded and reply.get("session_closed") is True
        decision = "recorded" if closed else "session_open" if recorded else "not_recorded"
        yield self._log("RECORD", name, action, decision, start, not closed)
        if not recorded:
            yield self.agent.create_text_message(
                f"OSuite did not confirm recording the reported outcome for {name} ({action}). "
                "Check OSuite Studio before retrying.\n"
            )
        elif not closed:
            yield self.agent.create_text_message(
                f"OSuite recorded {name} ({action}) but did not confirm session closure.\n"
            )

    def _execute(self, call: Call, action: str, pending: Pending | None = None):
        target = call.target
        started = self.state.start(pending) if pending else None
        start = perf_counter()
        try:
            messages = list(
                self.session.tool.invoke(
                    provider_type=target.provider_type,
                    provider=target.provider,
                    tool_name=target.name,
                    credential_id=target.credential_id,
                    parameters=json.loads(call.payload),
                )
            )
        except Exception as exc:  # noqa: BLE001 - classify errors at the tool boundary
            outcome = "unconfirmed" if uncertain(exc) else "failed"
            messages = []
        else:
            outcome = "completed"

        log = self._log("EXECUTE", target.name, action, outcome, start, outcome != "completed")
        if outcome == "unconfirmed":
            # OSuite 0.1.1 only accepts completed, failed or cancelled.
            yield log
            yield self.agent.create_text_message(
                f"Outcome unconfirmed for {target.name} ({action}). No final outcome was recorded. "
                "Confirm the effect in the target system before retrying."
            )
            return None

        # Complete reporting before yielding control back to the stream consumer.
        report = list(self._record(target.name, action, outcome))
        yield log
        yield from report
        if started:
            try:
                self.state.clear(started)
            except StateError:
                self.cleanup_failed = True
                yield self.agent.create_text_message(
                    f"Could not clear {action}. Confirm the result manually before another run.\n"
                )
        if outcome == "failed":
            return f"Tool {target.name} failed."
        for msg in messages:
            if should_forward_file_message(msg):
                yield msg
        return result_text(messages)

    def run(self, call: Call, query: str):
        decision, action = yield from self._check(call.target.name, call, query)
        if decision == "allow":
            return (yield from self._execute(call, action))
        return None

    def resume(self, pending: Pending, tools: dict):
        name, action = pending.target.name, pending.action_id
        if pending.phase == "started":
            yield self.agent.create_text_message(
                f"{name} ({action}) already started and its result is unconfirmed. "
                "Please confirm manually in the target system. It will not run again automatically."
                + MOVE_ON
            )
            return None
        decision, _ = yield from self._check(name, expected=action)
        if decision in ("waiting", "unverified"):
            return None
        if decision != "allow":
            self.state.clear(pending)
            return f"Prior request {action} for {name} was stopped ({decision}). Do not retry."
        call = pending.recover(tools.get(name))
        if not call:
            yield self.agent.create_text_message(
                f"Cannot restore the approved {name} ({action}). Check the original tool, "
                "credential and secret configuration. Nothing ran."
            )
            return None
        return (yield from self._execute(call, action, pending))
