# PR Packet: MCP Examples

## Proposed angle

Add a governed tool-call example for MCP servers.

Important: the MCP reference servers repository is not the right place for a third-party server listing. The practical first move is to publish through the MCP Registry path and keep any `modelcontextprotocol/servers` PR limited to a protocol-feature demonstration if maintainers want it.

## Why maintainers may care

MCP servers expose tools that can read data, write systems, send messages, trigger workflows, or call external APIs. A server-side governance checkpoint gives implementers a safer pattern for high-impact tools.

## Example story

```text
Before executing a tool, the server creates an action envelope from the tool name, input, runtime, actor, policy profile, and expected effect. A reviewer or policy engine returns a verdict. If approved, the server issues a bounded lease and executes only while that lease is valid. The outcome is recorded after execution.
```

## PR posture

Keep the example transport-neutral. Avoid requiring OSuite credentials. Use the local mock reviewer by default.

## Registry posture

The MCP artifact should present itself as:

```text
an MCP server that demonstrates pre-execution review, approval-bound tool calls, and outcome receipts
```

not:

```text
an MCP server that sells OSuite
```

## Candidate server tools

- `review_planned_tool_call`: create an action envelope and return a verdict.
- `check_approval_lease`: verify that a bounded lease still applies to the action hash.
- `record_tool_outcome`: attach a final outcome receipt after the tool runs or is blocked.

## Suggested registry description

```text
Reference MCP server for action-bound governance. It reviews a planned tool call before execution, binds approval to a canonical action hash, and records an outcome receipt for replayable audit.
```

## Suggested title

`Add governed tool-call example with action-bound approval`
