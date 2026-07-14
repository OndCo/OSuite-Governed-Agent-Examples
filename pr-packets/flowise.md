# PR Packet: Flowise

## Proposed angle

Add a governance checkpoint tool/node pattern that can sit before write-capable tools in a Flowise agent workflow.

## Why maintainers may care

Flowise is often used by teams that want agent workflows without deep framework engineering. That makes a visible governance checkpoint especially useful:

```text
agent plan -> governance checkpoint -> approved tool path or blocked path -> outcome record
```

The strongest initial contribution is a no-code friendly node spec or example chatflow, not a full vendor integration.

## PR posture

Avoid requiring an OSuite account in the first PR. The node should support:

- local/mock reviewer mode;
- external webhook reviewer mode;
- optional OSuite reviewer mode as a configuration example.

## Candidate locations

```text
packages/components/nodes/tools/OSuiteGovernance
```

or a generic name if maintainers prefer vendor-neutral:

```text
packages/components/nodes/tools/GovernanceCheckpoint
```

## Candidate fields

- `policyProfile`
- `actionKind`
- `actionGoal`
- `targetType`
- `targetValue`
- `effects`
- `reviewerMode`
- `reviewerWebhookUrl`
- `failClosed`

## Suggested title

`Add governance checkpoint tool for approval-bound agent actions`

## Suggested opening comment

```text
This contribution proposes a small checkpoint tool for Flowise agent workflows. It creates a structured action object before a side-effecting tool runs, asks a reviewer or policy endpoint for a verdict, and blocks execution unless approval is bound to the planned action.

The first version can run in local/mock mode and does not require an OSuite account.
```
