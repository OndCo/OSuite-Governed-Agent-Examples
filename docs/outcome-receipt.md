# Outcome Receipt

An outcome receipt records what happened after the governed action ran or was blocked.

It should preserve:

- the action hash;
- the approval lease hash;
- the final status;
- a short summary;
- the observation time.

Example:

```json
{
  "schema_version": "osuite.outcome_receipt.v1",
  "action_hash": "sha256:...",
  "lease_hash": "sha256:...",
  "status": "completed",
  "summary": "Tests completed without mutating production systems.",
  "outcome_hash": "sha256:..."
}
```

The outcome receipt is what turns approval into operational evidence. Without it, a system can show that something was approved, but not whether the final action matched the approval or what result followed.
