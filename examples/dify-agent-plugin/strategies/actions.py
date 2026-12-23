"""Build a single call snapshot and persist only its non-secret fields."""

import hashlib
import json
import re
from typing import Any, Literal
from uuid import uuid4

from dify_plugin.entities.tool import ToolParameter, ToolProviderType
from dify_plugin.interfaces.agent import ToolEntity
from pydantic import BaseModel, ConfigDict, Field

SECRET_NAME = re.compile(
    r"secret|password|passwd|passphrase|token|authorization|credential|cookie|"
    r"(?:api|access|private|signing|auth|client|encryption|session)key|"
    r"^(?:key|pwd|auth|bearer|signature|sessionid)$"
)
INLINE = re.compile(
    r"""(?ix)\b(?:bearer\s+|(?:api[_-]?key|password|secret|token|authorization)"""
    r"""["']?\s*[:=]\s*["']?(?:(?:bearer|basic)\s+)?)[^\s,;"']+"""
)
ACTION_ID = r"^[a-zA-Z0-9_.:-]{1,200}$"


def encode(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def sensitive(name: str, tool: ToolEntity) -> bool:
    key = re.sub(r"[^a-z0-9]", "", name.lower())
    return bool(SECRET_NAME.search(key)) or any(
        p.name.casefold() == name.casefold() and p.type == ToolParameter.ToolParameterType.SECRET_INPUT
        for p in tool.parameters
    )


def public_fields(value, tool, secrets):
    if isinstance(value, list):
        return [public_fields(item, tool, secrets) for item in value]
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if sensitive(key, tool) or (
                isinstance(item, dict) and item.get("type") in ("secret", "secret-input")
            ):
                collect_values(item, secrets)
            else:
                result[key] = public_fields(item, tool, secrets)
        return result
    return value


def collect_values(value, secrets):
    if isinstance(value, str) and value:
        secrets.add(value)
    elif isinstance(value, (dict, list)):
        for item in value.values() if isinstance(value, dict) else value:
            collect_values(item, secrets)


def redact(text: str, secrets: set[str]) -> str:
    for secret in sorted(secrets, key=len, reverse=True):
        text = text.replace(secret, "[redacted]")
    return INLINE.sub("[redacted]", text)


def restore(saved, runtime):
    """Fill omitted values from Dify only. The full snapshot must then match."""
    if isinstance(saved, dict) and isinstance(runtime, dict):
        return {**runtime, **{k: restore(v, runtime.get(k)) for k, v in saved.items()}}
    if isinstance(saved, list) and isinstance(runtime, list):
        return [restore(v, runtime[i]) if i < len(runtime) else v for i, v in enumerate(saved)]
    return saved


class Target(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    provider: str
    provider_type: ToolProviderType
    name: str
    credential_id: str | None

    @classmethod
    def of(cls, tool: ToolEntity):
        return cls(
            provider=tool.identity.provider,
            provider_type=tool.provider_type,
            name=tool.identity.name,
            credential_id=tool.credential_id,
        )


class Call:
    def __init__(self, tool: ToolEntity, arguments: dict):
        self.target = Target.of(tool)
        # Serialize once to detach nested values from model and runtime objects.
        self.payload = encode(arguments)
        self.secrets = set()
        fields = public_fields(json.loads(self.payload), tool, self.secrets)
        self.public = self._scrub(fields)

    def _scrub(self, value):
        if isinstance(value, dict):
            return {k: self._scrub(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._scrub(v) for v in value]
        return redact(value, self.secrets) if isinstance(value, str) else value

    def review(self, query: str) -> dict:
        args = encode(self.public)
        return {
            "goal": redact(query, self.secrets)[:500],
            "proposed_action": f"{self.target.name}({args})",
            "systems_touched": f"{self.target.provider},{self.target.name}",
            "tool_input": args,
            "action_kind": "workflow",
            "risk_level": 50,
        }

    def fingerprint(self, action_id: str) -> str:
        data = encode([action_id, self.target.model_dump(mode="json"), self.payload])
        return hashlib.sha256(data.encode()).hexdigest()


class Pending(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action_id: str = Field(pattern=ACTION_ID)
    target: Target
    parameters: dict[str, Any]
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase: Literal["waiting", "started"]
    attempt: str | None = None

    @classmethod
    def waiting(cls, call: Call, action_id: str):
        return cls(
            action_id=action_id,
            target=call.target,
            parameters=call.public,
            fingerprint=call.fingerprint(action_id),
            phase="waiting",
        )

    def recover(self, tool: ToolEntity | None) -> Call | None:
        if tool is None or Target.of(tool) != self.target:
            return None
        call = Call(tool, self.parameters)
        if call.fingerprint(self.action_id) != self.fingerprint:
            call = Call(tool, restore(self.parameters, dict(tool.runtime_parameters)))
        if call.fingerprint(self.action_id) == self.fingerprint and call.public == self.parameters:
            return call
        return None


class StateError(Exception):
    """Storage was unavailable, corrupt or changed since the last read."""


class Conversation:
    def __init__(self, session):
        self.session = session
        app, chat = session.app_id, session.conversation_id
        self.key = f"osuite:{len(app)}:{app}:{chat}" if app and chat else None

    def load(self) -> Pending | None:
        if not self.key:
            return None
        try:
            storage = self.session.storage
            # The SDK can raise for an absent key. Older adapters return None.
            if hasattr(storage, "exist") and storage.exist(self.key) is False:
                return None
            raw = storage.get(self.key)
            if raw is None and not hasattr(storage, "exist"):
                return None
            return Pending.model_validate_json(raw)
        except Exception as exc:
            raise StateError from exc

    def save(self, pending: Pending, previous: Pending | None = None):
        if not self.key or self.load() != previous:
            raise StateError
        try:
            self.session.storage.set(self.key, pending.model_dump_json().encode())
        except Exception as exc:
            raise StateError from exc
        if self.load() != pending:
            raise StateError

    def start(self, pending: Pending) -> Pending:
        started = pending.model_copy(update={"phase": "started", "attempt": uuid4().hex})
        self.save(started, previous=pending)
        return started

    def clear(self, pending: Pending):
        if self.load() != pending:
            raise StateError
        try:
            self.session.storage.delete(self.key)
        except Exception as exc:
            raise StateError from exc
        if self.load() is not None:
            raise StateError
