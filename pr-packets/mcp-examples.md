# PR Packet: MCP Examples

## Proposed angle

Add a governed tool-call example for MCP servers.

## Why maintainers may care

MCP servers expose tools that can read data, write systems, send messages, trigger workflows, or call external APIs. A server-side governance checkpoint gives implementers a safer pattern for high-impact tools.

## Example story

```text
Before executing a tool, the server creates an action envelope from the tool name, input, runtime, actor, policy profile, and expected effect. A reviewer or policy engine returns a verdict. If approved, the server issues a bounded lease and executes only while that lease is valid. The outcome is recorded after execution.
```

## PR posture

Keep the example transport-neutral. Avoid requiring OSuite credentials. Use the local mock reviewer by default.

## Suggested title

`Add governed tool-call example with action-bound approval`
