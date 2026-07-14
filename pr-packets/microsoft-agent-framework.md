# PR Packet: Microsoft Agent Framework

## Proposed angle

Add a Python sample that combines tool approval with an explicit action envelope and bounded approval lease.

## Why maintainers may care

Microsoft Agent Framework already has samples for tool approval, human-in-the-loop workflows, middleware, and checkpoints. The missing educational bridge is how to make an approval portable and replayable across runtimes:

```text
tool request -> action envelope -> approval request -> approval lease -> tool execution -> outcome receipt
```

## PR posture

Frame this as a sample for enterprise teams that need auditable tool approval. Do not require OSuite credentials. Use a local reviewer function by default.

## Candidate location

```text
python/samples/03-workflows/tool-approval/action_bound_tool_approval.py
```

or, if maintainers prefer middleware:

```text
python/samples/02-agents/middleware/action_bound_approval_middleware.py
```

## Sample requirements to preserve

- Follow the repository sample style.
- Include PEP 723 metadata if external dependencies are needed.
- Avoid external dependencies in the first PR if possible.
- Include a safe read-only path and a blocked/approval-required path.
- Show that approval is bound to `action_hash`.

## Suggested title

`Add action-bound tool approval sample`

## Suggested opening comment

```text
This sample demonstrates a small approval pattern for side-effecting tools. Before a tool executes, the sample creates a canonical action envelope and binds approval to the resulting action hash. The local reviewer can be replaced by a customer's approval queue or policy service.

The goal is to complement the existing tool-approval samples with a replayable approval object, not to add a vendor-specific dependency.
```
