# Proof Bundle

A proof bundle ties the governed action chain together:

- action envelope;
- approval lease;
- outcome receipt;
- optional external verifier references.

The bundle is designed to be replayable and inspectable. A reviewer should be able to reconstruct:

- what action was requested;
- what policy and runtime context existed;
- what approval applied;
- whether the approval was scoped to this action;
- what outcome was observed;
- whether any external checkpoint reference exists.

## External verifier references

External verifiers can strengthen evidence quality, but they should not become the governance authority by default.

A verifier reference should be attached as evidence:

```json
{
  "provider": "example-verifier",
  "phase": "pre_authorization",
  "action_hash": "sha256:...",
  "evidence_hash": "sha256:...",
  "decision_ref": "verifier-event-123",
  "source_class": "osuite_checkpoint",
  "mapping_status": "mapped",
  "verification_valid": true
}
```

This repository keeps verifier integration abstract. OSuite production integrations can bind this reference to managed verifier network billing, account mapping, and partner proof checks.
