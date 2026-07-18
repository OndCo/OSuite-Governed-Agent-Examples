# Governed Action Pattern

Agent frameworks usually expose a tool call, a workflow node, a command, or a function invocation. That object is not always enough for enterprise governance. It may be raw text, framework-specific, mutable, or missing information about actor, authority, target, policy, and consequence.

The governed action pattern introduces a portable object model:

1. **Action envelope**: a canonical representation of what the agent intends to do.
2. **Decision**: a policy or reviewer verdict over that canonical action.
3. **Approval lease**: a scoped, expiring approval bound to the action hash.
4. **Outcome receipt**: the observed result after execution.
5. **Proof bundle**: a replayable record tying the envelope, lease, outcome, and optional external verifier references together.

This is not meant to replace framework-native traces. It gives traces a governance object they can attach to.

## Why raw text is not enough

An approval over text can drift. A wrapper can rewrite the command, a tool can retry with different arguments, or a workflow can reuse a previous approval for a nearby action. If the consequence changes, the approval should no longer apply.

The reference implementation hashes the canonical action envelope. The approval lease binds to that hash. A changed target, policy version, runtime, or effect creates a different hash.

## Minimal lifecycle

```text
proposed action
  -> createActionEnvelope()
  -> reviewer.review(envelope)
  -> createApprovalLease(envelope, reviewer, decision)
  -> execute only if verifyApprovalLease() is valid
  -> createOutcomeReceipt()
  -> createProofBundle()
```

## Production replacement points

The local mock reviewer can be replaced by:

- OSuite Studio policy review;
- a customer policy engine;
- a security approval queue;
- a framework-native interrupt/human review path;
- an external verifier checkpoint.

The important boundary is that these systems review the same canonical action object rather than a free-form summary.
When an external verifier is used, its source class should be derived from an authenticated mediator identity, and its returned decision reference should bind to the same canonical action hash.
