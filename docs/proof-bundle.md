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
  "source_class": "independent_mediator",
  "mapping_status": "verified_checkpoint",
  "verification_valid": true,
  "reference_composition": {
    "composition": "agent_to_osuite_checkpoint_to_external_review",
    "source_class_derivation": "bearer_key_registry",
    "externally_challengeable": true
  },
  "cava_execution_binding": {
    "status": "matched",
    "approved_cava_fingerprint": "sha256:...",
    "execution_cava_fingerprint": "sha256:..."
  }
}
```

The important detail is that `source_class` should be derived by the verifier from the authenticated calling boundary, not supplied by the agent as a label. OSuite production integrations can bind this reference to managed verifier network billing, account mapping, partner proof checks, and approval-vs-execution divergence detection.
