# PR Packet: LangGraph

## Proposed angle

Add an action-bound approval checkpoint example for LangGraph.

## Why maintainers may care

LangGraph already supports stateful workflows and human-in-the-loop interrupts. This example strengthens the review object: the interrupt should be over a canonical action envelope, and continuation should require a bounded approval lease.

## Example graph

```text
plan_action
  -> governance_checkpoint
  -> execute_or_stop
  -> outcome_receipt
```

## PR posture

Frame this as a precise human-in-the-loop pattern, not as a replacement for LangGraph interrupts.

## Suggested title

`Add action-bound approval checkpoint example`
