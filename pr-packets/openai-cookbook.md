# PR Packet: OpenAI Cookbook

## Proposed angle

Add an article or example showing how to govern high-impact tool execution with an action envelope and approval lease.

## Why maintainers may care

OpenAI Agents SDK guardrails are useful for input and output checks. Tool-using agents also need a pattern for actions that create operational consequences.

## Example scope

- Customer message draft.
- Repository publish.
- External API write.
- Read-only research action.

The example should show:

1. create action envelope before tool execution;
2. classify action effects;
3. require approval lease for external write;
4. record final outcome.

## PR posture

Keep it educational. Do not require an OSuite account. Mention OSuite only in an "in production, replace the mock reviewer with your governance system" note.
