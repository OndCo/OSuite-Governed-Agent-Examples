# PR Packet: Agent Observability Platforms

## Proposed angle

Attach governed action evidence to traces.

## Why this matters

Observability systems can show that a tool call happened. Governance evidence explains whether that tool call was allowed, approval-bound, blocked, or executed inside a lease.

## Suggested trace metadata

```json
{
  "osuite.action_hash": "sha256:...",
  "osuite.action_kind": "source_control.push",
  "osuite.policy_profile": "deployment_protected",
  "osuite.approval_state": "approved",
  "osuite.approval_lease_hash": "sha256:...",
  "osuite.outcome_status": "completed",
  "osuite.proof_hash": "sha256:..."
}
```

## PR posture

This is not a Datadog-specific packet. It can be adapted to Langfuse, OpenTelemetry, Datadog, or any trace platform.
