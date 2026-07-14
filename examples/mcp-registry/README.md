# MCP Registry Path

The MCP reference servers repository is not the preferred place to list third-party servers. For OSuite, the practical path is:

1. keep the governed MCP server example small and runnable;
2. publish the package under a clear MCP name;
3. submit it through the MCP Registry path;
4. only open a `modelcontextprotocol/servers` PR if maintainers want a protocol-feature example rather than a third-party listing.

## Proposed server purpose

```text
An MCP server that demonstrates action-bound governance for planned tool calls.
It creates a canonical action envelope, returns a verdict, verifies approval
leases, and records final outcomes.
```

## Candidate tools

| Tool | Purpose |
| --- | --- |
| `review_planned_tool_call` | Convert a planned MCP tool call into an action envelope and verdict. |
| `check_approval_lease` | Confirm that an approval lease is still valid for the action hash. |
| `record_tool_outcome` | Attach an outcome receipt after execution or blocking. |

## Keep it vendor-neutral

The default server should run with a local mock reviewer. OSuite Studio should be documented as one production reviewer option, not as a required account.

