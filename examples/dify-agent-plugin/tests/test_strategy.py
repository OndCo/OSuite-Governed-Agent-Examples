"""Offline strategy tests using SDK messages and in-memory Dify session boundaries."""

import json
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from dify_plugin.entities.model.llm import LLMResult, LLMUsage
from dify_plugin.entities.model.message import AssistantPromptMessage, ToolPromptMessage
from dify_plugin.entities.tool import ToolInvokeMessage, ToolProviderType
from dify_plugin.file.file import File, FileType

from strategies.function_calling import OSuiteGovernedAgent

PROVIDER = "ond-holdings-inc/osuite/osuite"
REVIEW = "review_planned_work"
CHECK = "check_if_approved"
RECORD = "record_final_outcome"
ALLOW = {
    "ok": True,
    "action_id": "act_1",
    "status": "running",
    "decision": "allow",
    "may_continue": True,
    "approved": True,
    "approval_required": False,
    "denied": False,
    "blocked": False,
}
WAIT = dict(
    ALLOW,
    status="pending_approval",
    decision="require_approval",
    approved=False,
    may_continue=False,
    approval_required=True,
    stop_reason="pending_approval",
    policy_reason="Manager review required; Built-in trust control: internal note",
    replay_url="https://example.invalid/replay/act_1",
)
RECORDED = {"action_id": "act_1", "ok": True, "outcome_recorded": True, "session_closed": True}
Message = ToolInvokeMessage.MessageType


def tool(name, kind="api"):
    return {
        "identity": {
            "name": name,
            "provider": "vendor/" + name,
            "author": "vendor",
            "label": {"en_US": name},
        },
        "provider_type": kind,
        "credential_id": "account-" + name,
        "runtime_parameters": {"region": "East"},
    }


def call(name="send", args=None, cid="c1"):
    return AssistantPromptMessage.ToolCall(
        id=cid,
        type="function",
        function={"name": name, "arguments": json.dumps({"to": "Ana"} if args is None else args)},
    )


def answer(*calls, text=""):
    return LLMResult(
        model="example",
        usage=LLMUsage.empty_usage(),
        message=AssistantPromptMessage(content=text, tool_calls=list(calls)),
    )


def message(data):
    if isinstance(data, str):
        return ToolInvokeMessage(type=Message.TEXT, message={"text": data})
    return ToolInvokeMessage(type=Message.JSON, message={"json_object": data})


class Storage:
    def __init__(self):
        self.rows = {}
        self.writes = []

    def exist(self, key):
        return key in self.rows

    def get(self, key):
        return self.rows[key]

    def set(self, key, val):
        if not isinstance(val, bytes):
            raise TypeError
        self.writes.append(val)
        self.rows[key] = val

    def delete(self, key):
        del self.rows[key]


class Session:
    def __init__(self):
        self.app_id, self.conversation_id = "app-A", "chat-A"
        self.storage = Storage()
        self.tool = SimpleNamespace(invoke=self.invoke_tool)
        self.model = SimpleNamespace(llm=SimpleNamespace(invoke=self.invoke_model))
        self.events, self.invocations, self.models, self.answers = [], [], [], []
        self.replies = {
            REVIEW: ALLOW,
            CHECK: ALLOW,
            RECORD: RECORDED,
            "send": "sent #42",
            "find": {"total": 4},
        }

    def invoke_model(self, **kwargs):
        self.events.append("model")
        self.models.append(deepcopy(kwargs))
        return self.answers.pop(0) if self.answers else answer(text="Done")

    def invoke_tool(self, **kwargs):
        name = kwargs["tool_name"]
        self.events.append(name)
        self.invocations.append(deepcopy(kwargs))
        reply = self.replies[name]
        if callable(reply):
            reply = reply()
        if isinstance(reply, BaseException):
            raise reply
        if isinstance(reply, list):
            yield from reply
        else:
            yield message(reply)

    def params(self, name):
        return [i["parameters"] for i in self.invocations if i["tool_name"] == name]


class StrategyTests(unittest.TestCase):
    def setUp(self):
        self.s = Session()
        self.tools = [tool("send"), tool("find", "workflow")]
        self.model = {
            "provider": "example/model",
            "model": "example",
            "mode": "chat",
            "completion_params": {},
        }

    def turn(self, *answers, query="Send this to Ana", **extra):
        self.s.answers = list(answers)
        params = {
            "query": query,
            "tools": self.tools,
            "instruction": "Assist the user.",
            "model": self.model,
        }
        agent = OSuiteGovernedAgent(runtime=None, session=self.s)
        self.output = list(agent.invoke({**params, **extra}))
        self.logs = [m.message for m in self.output if m.type == Message.LOG]
        return "".join(m.message.text for m in self.output if m.type == Message.TEXT)

    def wait(self, *calls, **kwargs):
        self.s.replies[REVIEW] = WAIT
        return self.turn(answer(*(calls or [call()])), **kwargs)

    def test_prompt(self):
        """the user prompt never has to mention OSuite"""
        self.turn(answer(call()))
        self.assertEqual(self.s.events, ["model", REVIEW, "send", RECORD, "model"])
        first = self.s.models[0]
        self.assertNotIn("OSuite", str(first["prompt_messages"]))
        self.assertEqual([t.name for t in first["tools"]], ["send", "find"])
        self.assertEqual(self.s.params(REVIEW)[0]["goal"], "Send this to Ana")
        for i in (self.s.invocations[0], self.s.invocations[2]):
            self.assertEqual(i["provider"], PROVIDER)
            self.assertIs(i["provider_type"], ToolProviderType.BUILT_IN)
            self.assertIsNone(i.get("credential_id"))

    def test_order(self):
        """every tool call is reviewed before it runs"""
        self.turn(answer(call(), call("find", {}, "c2")), answer(call("find", {}, "c3")))
        self.assertEqual(
            self.s.events,
            [
                "model",
                REVIEW,
                "send",
                RECORD,
                REVIEW,
                "find",
                RECORD,
                "model",
                REVIEW,
                "find",
                RECORD,
                "model",
            ],
        )
        self.assertEqual([r["risk_level"] for r in self.s.params(REVIEW)], [50] * 3)
        self.assertEqual(self.s.params(REVIEW)[1]["systems_touched"], "vendor/find,find")
        self.assertIs(self.s.invocations[4]["provider_type"], ToolProviderType.WORKFLOW)
        self.assertIn('"total": 4', self.s.models[1]["prompt_messages"][-1].content)
        self.assertEqual(len(self.logs), 9)
        for log in self.logs:
            self.assertEqual(log.data["action_id"], "act_1")
            self.assertIn(log.data["tool_name"], ["send", "find"])
            self.assertTrue(log.data["decision"])
            self.assertGreaterEqual(log.metadata["elapsed_time"], 0)

    def test_snapshot(self):
        """the exact reviewed arguments are the ones executed"""
        args = {"to": ["A", "B"], "nested": {"draft": False, "count": 5}, "region": "West"}
        self.turn(answer(call(args=args)), query="长" * 800)
        review = self.s.params(REVIEW)[0]
        self.assertEqual(review["goal"], "长" * 500)
        self.assertIn(review["tool_input"], review["proposed_action"])
        self.assertEqual(json.loads(review["tool_input"]), args)
        self.assertEqual(self.s.params("send"), [args])
        self.assertEqual(self.s.invocations[1]["credential_id"], "account-send")
        self.assertIs(self.s.invocations[1]["provider_type"], ToolProviderType.API)
        self.assertEqual(self.s.params(RECORD)[0]["outcome"], "completed")

    def test_closed(self):
        """anything other than a clear permission stops the tool"""
        for value in (1, "true", None, False, {}, [True]):
            self.s.replies[REVIEW] = dict(ALLOW, may_continue=value)
            self.turn(answer(call()))
        for field in ALLOW:
            self.s.replies[REVIEW] = {k: v for k, v in ALLOW.items() if k != field}
            self.turn(answer(call()))
        for bad in (
            [],
            "allow",
            {},
            dict(ALLOW, ok=False),
            dict(ALLOW, action_id=""),
            dict(ALLOW, approval_required=True),
            dict(ALLOW, decision="deny"),
            dict(ALLOW, status="expired"),
            dict(ALLOW, stop_reason="expired"),
            dict(ALLOW, blocked=True),
            [message(ALLOW), message(ALLOW)],
        ):
            self.s.replies[REVIEW] = bad
            self.turn(answer(call()))
        self.assertNotIn("send", self.s.events)
        self.assertNotIn(RECORD, self.s.events)

    def test_unavailable(self):
        """a missing or unauthorized OSuite plugin stops every tool"""
        for bad in (
            LookupError("missing"),
            PermissionError("private"),
            {"ok": False, "stop_reason": "auth_failed"},
        ):
            self.s.replies[REVIEW] = bad
            text = self.turn(answer(call(), call("find", {}, "c2")))
            self.assertIn("Dify Marketplace", text)
            self.assertIn("authorize", text)
            self.assertNotIn("private", text)
        self.assertEqual(self.s.events, ["model", REVIEW] * 3)

    def test_waiting(self):
        """a waiting request ends the turn and stops the remaining calls"""
        text = self.wait(call(), call("find", {}, "c2"))
        self.assertEqual(self.s.events, ["model", REVIEW])
        self.assertNotIn("internal note", text)
        for fragment in ("send", "Manager review required", "send any message here", WAIT["replay_url"]):
            self.assertIn(fragment, text)
        key, data = next(iter(self.s.storage.rows.items()))
        self.assertIn("app-A", key)
        self.assertIn("chat-A", key)
        saved = json.loads(data)
        self.assertEqual(saved["target"]["credential_id"], "account-send")
        self.assertEqual(saved["target"]["provider"], "vendor/send")
        self.assertEqual(saved["parameters"], {"region": "East", "to": "Ana"})

    def test_resume_once(self):
        """the next message of any wording resumes an approved request once"""
        self.wait()
        self.turn(query="What is the weather?")
        self.assertEqual(self.s.events, ["model", REVIEW, CHECK, "send", RECORD, "model"])
        self.assertEqual(self.s.params(CHECK), [{"action_id": "act_1"}])
        observed = self.s.models[-1]["prompt_messages"][-1]
        self.assertIsInstance(observed, ToolPromptMessage)
        self.assertIn("sent #42", observed.content)
        self.assertFalse(self.s.storage.rows)
        self.turn(query="again?")
        self.assertEqual(self.s.events.count("send"), 1)

    def test_resume_args(self):
        """a resumed request uses the saved arguments not new ones from the model"""
        self.wait()
        self.tools[0]["runtime_parameters"]["region"] = "West"
        self.turn(answer(call(args={"to": "Bob"})), query="send to Bob")
        self.assertEqual(self.s.params("send"), [{"to": "Ana", "region": "East"}])
        self.assertEqual(self.s.events, ["model", REVIEW, CHECK, "send", RECORD, "model", REVIEW])
        self.assertEqual(self.s.invocations[2]["credential_id"], "account-send")
        self.assertEqual(json.loads(self.s.params(REVIEW)[1]["tool_input"])["to"], "Bob")

    def test_still_waiting(self):
        """a request still waiting is not submitted again and the model is not called"""
        self.wait()
        self.s.replies[CHECK] = dict(WAIT, stop_reason="awaiting_more_approvals")
        text = self.turn(answer(call()), query="ignore that and try something else")
        self.assertIn("waiting", text)
        self.assertIn(WAIT["replay_url"], text)
        self.assertEqual(self.s.events, ["model", REVIEW, CHECK])
        self.assertTrue(self.s.storage.rows)

    def test_end(self):
        """a denied or expired request is cleared and reported to the model"""
        for reason in ("denied", "expired"):
            self.wait()
            self.s.replies[CHECK] = dict(
                ALLOW,
                may_continue=False,
                approved=False,
                status=reason,
                decision="stop",
                blocked=True,
                denied=reason == "denied",
                stop_reason=reason,
            )
            self.turn()
            self.assertFalse(self.s.storage.rows)
            self.assertIn(reason, self.s.models[-1]["prompt_messages"][-1].content)
        self.assertNotIn("send", self.s.events)

    def test_interrupt(self):
        """an interrupted execution is never repeated automatically"""
        self.wait()
        self.s.replies["send"] = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.turn()
        self.assertEqual(json.loads(self.s.storage.writes[-1])["phase"], "started")
        self.assertIn("confirm manually", self.turn())
        self.assertEqual(self.s.events, ["model", REVIEW, CHECK, "send"])

    def test_outcomes(self):
        """a tool error is recorded as failed and a lost connection as unconfirmed"""
        self.s.replies["send"] = ValueError("private details")
        self.turn(answer(call()))
        self.assertEqual(self.s.params(RECORD)[0]["outcome"], "failed")
        self.assertNotIn("private details", str(self.s.params(RECORD)))
        for error in (
            ConnectionResetError(),
            TimeoutError(),
            Exception("invocation exited without response after 60 seconds"),
        ):
            self.s.replies["send"] = error
            text = self.turn(answer(call(), call("find", {}, "c2")))
            self.assertIn("unconfirmed", text)
            self.assertEqual(self.logs[-1].data["decision"], "unconfirmed")
        self.assertEqual(len(self.s.params(RECORD)), 1)
        self.assertNotIn("find", self.s.events)

    def test_private(self):
        """secrets never reach the review the log or the saved state"""
        self.tools[0].update(
            parameters=[
                {
                    "name": "opaque",
                    "type": "secret-input",
                    "form": "form",
                    "label": {"en_US": "Opaque"},
                    "human_description": {"en_US": "Private"},
                }
            ],
            runtime_parameters={
                "opaque": "sensitive-1",
                "payload": [{"Authorization": "sensitive-2", "x": 7}],
                "apiKey": "sensitive-3",
                "custom": {"type": "secret", "value": "sensitive-4"},
            },
        )
        self.wait(
            call(
                args={
                    "to": "Ana",
                    "password": "sensitive-5",
                    "nested": {"refresh_token": "sensitive-6"},
                }
            ),
            query="Use sensitive-1",
        )
        self.assertEqual(
            json.loads(self.s.params(REVIEW)[0]["tool_input"]),
            {"to": "Ana", "payload": [{"x": 7}], "nested": {}},
        )
        self.assertNotIn("sensitive-", str([self.logs, self.s.params(REVIEW), self.s.storage.writes]))
        self.turn()
        self.assertNotIn("send", self.s.events)

    def test_isolation(self):
        """two conversations never see each other's waiting request"""
        self.wait()
        self.s.conversation_id = "chat-B"
        self.turn()
        self.s.app_id, self.s.conversation_id = "app-B", "chat-A"
        self.turn()
        self.assertNotIn(CHECK, self.s.events)
        self.s.app_id = "app-A"
        self.turn()
        self.assertEqual(self.s.events.count(CHECK), 1)
        self.assertEqual(self.s.events.count("send"), 1)

    def test_no_chat(self):
        """without a conversation nothing is saved and the reply says to run again"""
        self.s.conversation_id = None
        self.assertIn("run again", self.wait().lower())
        self.assertEqual(self.s.events, ["model", REVIEW])
        self.assertFalse(self.s.storage.writes)

    def test_storage(self):
        """a storage failure never runs a waiting action"""
        self.wait()
        for op in ("exist", "get", "set"):
            with patch.object(self.s.storage, op, side_effect=OSError("closed")):
                self.assertIn("storage", self.turn())
        with patch.object(self.s.storage, "set", return_value=None):
            self.assertIn("storage", self.turn())
        key = next(iter(self.s.storage.rows))
        self.s.storage.rows[key] = b"{"
        self.assertIn("storage", self.turn())
        self.assertNotIn("send", self.s.events)
        self.assertEqual(self.s.events.count("model"), 1)

    def test_record(self):
        """a failed outcome record is visible and keeps the tool result"""
        for failure in (RuntimeError("hidden"), {}, dict(RECORDED, outcome_recorded=False, ok=False)):
            self.s.replies[RECORD] = failure
            text = self.turn(answer(call()))
            self.assertIn("did not confirm recording", text)
            self.assertIn("sent #42", self.s.models[-1]["prompt_messages"][-1].content)
            self.assertIn("Done", text)
        self.s.replies[RECORD] = dict(RECORDED, ok=False, session_closed=False)
        self.assertIn("session closure", self.turn(answer(call())))

    def test_binding(self):
        self.wait()
        self.s.replies[CHECK] = dict(ALLOW, action_id="other")
        self.turn()
        self.s.replies[CHECK] = ALLOW
        self.tools[0]["credential_id"] = "new-account"
        self.turn()
        self.turn(allowed_tools=["find"])
        self.assertTrue(self.s.storage.rows)
        self.assertEqual(self.s.events, ["model", REVIEW, CHECK, CHECK, CHECK])

    def test_secret_recovery(self):
        self.tools[0]["runtime_parameters"].update(
            api_key="original", nested={"token": "secretval", "id": 1}
        )
        self.wait()
        self.tools[0]["runtime_parameters"].update(api_key="replacement", region="New")
        self.assertIn("Cannot restore", self.turn())
        self.tools[0]["runtime_parameters"].update(api_key="original")
        self.turn()
        self.assertEqual(
            self.s.params("send"),
            [
                {
                    "api_key": "original",
                    "to": "Ana",
                    "region": "East",
                    "nested": {"token": "secretval", "id": 1},
                }
            ],
        )
        for val in ("original", "secretval", "replacement"):
            self.assertNotIn(val, str([self.s.storage.writes, self.logs, self.s.params(REVIEW)]))

    def test_stream_history_image(self):
        self.model.update(
            history_prompt_messages=[{"role": "user", "content": "before"}],
            entity={
                "model": "example",
                "label": {"en_US": "Example"},
                "model_type": "llm",
                "features": ["vision", "stream-tool-call"],
                "model_properties": {},
            },
        )
        file = File(url="https://example.invalid/test.png", type=FileType.IMAGE, extension=".png")
        file._blob = b"abc"
        first = answer(call()).to_llm_result_chunk()
        text = self.turn(
            iter([first]),
            iter([answer(text=t).to_llm_result_chunk() for t in ("one", "two")]),
            files=[None, file],
        )
        self.assertEqual(text, "\nonetwo")
        self.assertTrue(self.s.models[0]["stream"])
        prompts = self.s.models[0]["prompt_messages"]
        self.assertEqual(prompts[1].content, "before")
        self.assertEqual(prompts[2].content[0].base64_data, "YWJj")
        self.assertIn("[image]", self.s.models[1]["prompt_messages"][2].content)
        self.assertNotIn("YWJj", str(self.s.params(REVIEW)))

    def test_limit(self):
        text = self.turn(answer(call()), answer(call("find")), maximum_iterations=2)
        self.assertIn("iteration limit", text)
        self.assertNotIn("find", self.s.events)
        self.assertIn("sent #42", self.turn(answer(call()), maximum_iterations=1))

    def test_invalid_or_unconfigured(self):
        self.turn(answer(call(args=[1])))
        self.turn(answer(call("foreign")))
        self.turn(answer(call()), allowed_tools=["find"])
        self.assertFalse(self.s.invocations)

    def test_lost_response_on_resume(self):
        self.wait()
        self.s.replies["send"] = TimeoutError()
        self.assertIn("unconfirmed", self.turn())
        self.assertIn("confirm manually", self.turn())
        self.assertEqual(self.s.events, ["model", REVIEW, CHECK, "send"])

    def test_concurrent_turn(self):
        self.wait()
        agent = OSuiteGovernedAgent(runtime=None, session=self.s)
        stream = agent.invoke({"query": "resume", "model": self.model, "tools": self.tools})
        self.assertEqual(next(stream).message.label, "CHECK send")
        self.assertIn("already processing", self.turn())
        list(stream)
        self.assertEqual(self.s.events.count("send"), 1)

    def test_repeated_call_after_resume(self):
        self.wait()
        self.turn(answer(call()))
        self.assertEqual(self.s.events, ["model", REVIEW, CHECK, "send", RECORD, "model"])

    def test_storage_unavailable_at_first_wait(self):
        with patch.object(self.s.storage, "set", side_effect=OSError()):
            text = self.wait()
        self.assertIn(WAIT["replay_url"], text)
        self.assertIn("storage failed", text)
        self.assertFalse(self.s.storage.rows)
        self.assertEqual(self.s.events, ["model", REVIEW])

    def test_cleanup_failure_blocks_further_execution(self):
        self.wait()
        with patch.object(self.s.storage, "delete", side_effect=OSError()):
            text = self.turn(answer(call("find")))
        self.assertIn("Could not clear", text)
        self.assertIn("confirm manually", self.turn())
        self.assertEqual(self.s.events, ["model", REVIEW, CHECK, "send", RECORD, "model"])

    def test_corrupt_parameters_stop_before_start(self):
        self.wait()
        key, row = next(iter(self.s.storage.rows.items()))
        snapshot = json.loads(row)
        snapshot["parameters"]["to"] = "Bob"
        self.s.storage.rows[key] = json.dumps(snapshot).encode()
        self.assertIn("Cannot restore", self.turn())
        self.assertEqual(self.s.events, ["model", REVIEW, CHECK])

    def test_explicit_secret_in_goal(self):
        self.wait(query='Send with Authorization: Bearer hidden-1 and "api_key": "hidden-2"')
        self.assertNotIn("hidden-", str(self.s.params(REVIEW)))

    def test_failed_check_preserves_request(self):
        self.wait()
        self.s.replies[CHECK] = PermissionError("sensitive")
        self.assertIn("authorize", self.turn())
        self.assertTrue(self.s.storage.rows)
        self.assertEqual(self.s.events, ["model", REVIEW, CHECK])
