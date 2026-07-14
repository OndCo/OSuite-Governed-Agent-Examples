# Action Envelope

The action envelope is the core object in this repository.

It answers:

- who or what is acting;
- which runtime produced the action;
- what the action intends to do;
- which systems or resources are targeted;
- what effects may occur;
- which policy profile and version apply;
- which evidence or context was available at review time.

## Required sections

```json
{
  "schema_version": "osuite.action_envelope.v1",
  "actor": {
    "id": "agent:codex",
    "type": "agent"
  },
  "runtime": {
    "id": "runtime:local-shell",
    "family": "shell"
  },
  "action": {
    "kind": "source_control.push",
    "goal": "Publish reviewed changes",
    "targets": [{ "type": "git.remote", "value": "origin/main" }],
    "effects": ["code_publication"]
  },
  "policy": {
    "profile": "deployment_protected",
    "version": "2026-07-14"
  },
  "action_hash": "sha256:..."
}
```

## Design rule

The envelope should represent consequence, not only syntax.

For example, these are different governance objects even if they are both shell commands:

- `ls -la`: read-only observation;
- `git push origin main`: external code publication;
- `curl -X POST ... -d @report.json`: external data egress.

That distinction is the public, minimal form of the CAVA idea: convert raw runtime behavior into a reviewable action object.
