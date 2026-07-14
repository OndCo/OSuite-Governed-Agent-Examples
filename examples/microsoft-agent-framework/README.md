# Microsoft Agent Framework Example

This folder contains the OSuite-side draft for a Microsoft Agent Framework contribution.

The intended upstream shape is a small Python sample that complements existing tool-approval and human-in-the-loop samples:

```text
tool request
  -> action envelope
  -> approval request
  -> bounded approval lease
  -> execute or block
  -> outcome receipt
```

The draft is dependency-free so the governance pattern can be reviewed without installing the framework. If it becomes an upstream PR, it should be translated into the repository's sample style and placed near the existing `03-workflows/tool-approval` examples.

## Why this matters

Tool approval becomes stronger when the reviewer approves a stable object rather than a natural-language summary. If the action target, policy profile, runtime, or effect changes, the action hash changes and the old approval no longer applies.

## Run

```bash
python governed_tool_approval.py
```

