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

1. OpenTelemetry GenAI semantic conventions: propose action governance attributes.
2. OWASP Agentic Security / Agentic Skills: contribute mitigation language and evidence patterns.
3. MCP examples: submit a governed tool-call example.
4. LangGraph examples: submit an action-bound approval checkpoint.
5. OpenAI Cookbook: submit a guarded tool execution article or example.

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
