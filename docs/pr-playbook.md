# PR Playbook

The goal is to contribute a useful governance pattern without making maintainers feel like they are merging a vendor advertisement.

## Good PR shape

- Small example or documentation addition.
- No required OSuite account.
- Local mock reviewer included.
- Clear separation between open reference pattern and managed OSuite product.
- Framework-native language.
- Links to schemas only when useful.

## Bad PR shape

- "Please integrate OSuite."
- Large dependency on OSuite SaaS.
- Marketing claims in framework docs.
- Broad architectural claims without runnable code.
- Example that only works with private credentials.

## Target order

1. LangGraph: contribute an action-bound approval checkpoint example around interruptible workflows.
2. MCP ecosystem: publish the governed tool-call server to the MCP Registry; avoid adding a third-party server listing to the reference servers repo.
3. Microsoft Agent Framework: contribute a tool-approval sample that binds approval to an action envelope and lease.
4. OpenHands: contribute a small governed-command skill or documentation pattern for high-impact shell actions.
5. Flowise: contribute a no-code governance checkpoint tool/node pattern for agent workflows.

Secondary targets:

- OpenTelemetry GenAI semantic conventions: propose action governance attributes.
- OWASP Agentic Security: contribute mitigation language and evidence patterns.
- OpenAI Cookbook: submit a guarded tool execution article or example.
- LlamaIndex: keep third-party governance patterns in this repo unless maintainers request a cookbook/community location.
- Agent observability platforms: attach proof metadata to traces.

## Reusable PR description

```text
This PR adds a small example for action-bound governance in agent workflows.

The example is not intended to promote a vendor-specific service. It demonstrates a portable pattern:

- represent a proposed tool/action as a canonical action envelope;
- bind approval to the action hash;
- execute only while the approval lease is valid;
- record the final outcome as a receipt;
- preserve a proof bundle that can be replayed later.

The example uses a local mock reviewer by default so it can run without external accounts.
```

## Reviewer-friendly constraints

- Keep the first PR under roughly 250 lines unless the target repo requires more structure.
- Do not add OSuite SDK dependencies to upstream examples unless maintainers explicitly ask for a concrete provider integration.
- Prefer names like "external approval checkpoint", "governed tool call", and "action-bound approval" over OSuite-specific language.
- Include a short security note that approval is bound to a canonical action hash, not a plain-text prompt.
- Include a failure path: if approval is missing, expired, or bound to another action hash, execution does not proceed.
