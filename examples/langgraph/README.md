# LangGraph Example

This example shows the LangGraph-style placement for action-bound governance:

```text
plan node
  -> governance checkpoint node
  -> human interrupt or auto-approval
  -> tool execution node
  -> outcome receipt node
```

LangGraph already supports interruptible workflows and human-in-the-loop patterns. This example adds a stricter object model: the interrupt is over an action envelope, and the continuation requires an approval lease bound to the envelope hash.

Install optional dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
pip install langgraph
python graph.py
```
