# First-Tier PR Campaign

This document turns the first five ecosystem targets into concrete, low-spam contribution paths.

The goal is not to make every framework "support OSuite." The goal is to land a portable pattern that maintainers can accept on its own merits:

```text
proposed action -> action envelope -> approval decision -> bounded lease -> outcome receipt -> replayable proof
```

## Target matrix

| Rank | Repository | Best PR shape | Why it fits | Acceptance risk | Local packet |
| --- | --- | --- | --- | --- | --- |
| 1 | `langchain-ai/langgraph` | Example or docs page for action-bound approval around an interruptible workflow. | LangGraph already has state, interrupts, and HITL patterns; the missing piece is a canonical approval object. | Medium: examples may be selective, so keep it framework-native and vendor-neutral. | [`pr-packets/langgraph.md`](../../pr-packets/langgraph.md) |
| 2 | `modelcontextprotocol/servers` / MCP ecosystem | Publish to MCP Registry or add a protocol-feature example if maintainers want a reference pattern. | MCP tools are exactly where server-side action review belongs. | High for `servers` repo listings: third-party server listings are no longer the right path. Registry is the right first move. | [`pr-packets/mcp-examples.md`](../../pr-packets/mcp-examples.md) |
| 3 | `microsoft/agent-framework` | Python sample for tool approval where the approval request carries an action envelope and returns a lease. | The repo already has tool approval, HITL, middleware, and checkpoint samples. | Medium-low if framed as an educational sample and aligned with sample guidelines. | [`pr-packets/microsoft-agent-framework.md`](../../pr-packets/microsoft-agent-framework.md) |
| 4 | `OpenHands/OpenHands` | Small governed-command skill or security docs addition for approval-bound destructive actions. | OpenHands is a developer agent; shell, GitHub, and deployment actions need narrow approvals. | Medium-high: maintainers may prefer issue-first. Keep the first step as a discussion/issue with a tiny patch. | [`pr-packets/openhands.md`](../../pr-packets/openhands.md) |
| 5 | `FlowiseAI/Flowise` | Tool/node pattern for a governance checkpoint before write-capable tools. | Flowise has a broad tool catalog and a no-code user base; an approval checkpoint node is intuitive. | Medium: component contribution is heavier than docs. Start with a marketplace/example chatflow or node spec. | [`pr-packets/flowise.md`](../../pr-packets/flowise.md) |

## Recommended execution order

1. Open a LangGraph PR first because the pattern is clearest: graph state already has a checkpoint seam.
2. Publish the MCP package through the registry path instead of trying to list it in the reference servers repo.
3. Prepare a Microsoft Agent Framework sample after matching their sample metadata and file structure.
4. Open an OpenHands issue before PR, because the smallest useful change likely touches their agent behavior guidance.
5. Build a Flowise component only after validating the node contract locally; it has the highest UI/component maintenance burden.

## Messaging rule

Each PR should say:

```text
This contribution demonstrates action-bound approval. It uses a local mock reviewer by default and does not require OSuite credentials. Production teams can replace the mock reviewer with their own policy service, approval queue, or OSuite Studio.
```

Each PR should avoid:

```text
This integrates OSuite into your framework.
```

That distinction matters. We want maintainers to see a security pattern, not a vendor insertion.
