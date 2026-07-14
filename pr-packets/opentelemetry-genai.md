# PR Packet: OpenTelemetry GenAI Semantic Conventions

## Proposed angle

Add optional semantic attributes for governed agent actions.

## Why maintainers may care

OpenTelemetry GenAI conventions already cover LLM, agent, tool, and MCP telemetry. Agent governance needs a small vocabulary for pre-execution decisions and post-execution evidence.

## Suggested attributes

```text
gen_ai.agent.action.id
gen_ai.agent.action.kind
gen_ai.agent.action.hash
gen_ai.agent.action.effects
gen_ai.agent.policy.profile
gen_ai.agent.policy.version
gen_ai.agent.approval.state
gen_ai.agent.approval.lease_hash
gen_ai.agent.approval.expires_at
gen_ai.agent.outcome.status
gen_ai.agent.proof.hash
gen_ai.agent.external_verifier.provider
gen_ai.agent.external_verifier.ref
```

## PR posture

Do not mention OSuite in the attribute names. Mention this repository only as an implementation example if maintainers ask for a reference.

## Reusable description

```text
This proposal adds optional attributes for agent action governance. These fields help teams correlate a tool/action span with the pre-execution decision, policy version, approval lease, final outcome, and proof reference.

The goal is not to standardize one vendor's control plane. It is to give observability systems a portable vocabulary for agent actions that are approved, denied, blocked, or executed under bounded authorization.
```
