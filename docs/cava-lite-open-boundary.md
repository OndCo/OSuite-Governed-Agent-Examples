# CAVA-Lite Open Boundary

CAVA in OSuite is the layer that turns raw agent runtime behavior into structured action semantics.

This repository includes only **CAVA-lite**:

- simple shell command projection;
- portable action kinds;
- effect labels;
- deterministic action hashing;
- examples that show where richer parsing would attach.

It does not include:

- production parser packs;
- private customer packs;
- scoring weights;
- managed runtime enrichment;
- enterprise policy compilation;
- runtime exposure graph logic.

## Why include any CAVA-like component here?

The public examples need a bridge between raw runtime behavior and governance objects. A shell command like `git push origin main` should not be reviewed as arbitrary text. It should become:

```json
{
  "kind": "source_control.push",
  "targets": [{ "type": "git.remote", "value": "origin/main" }],
  "effects": ["code_publication"],
  "risk_hint": "external_write"
}
```

That is enough to teach the pattern without exposing OSuite's commercial implementation.
