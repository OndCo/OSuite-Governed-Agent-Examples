# OpenAI Agents SDK Example

This example shows the intended seam for OpenAI Agents SDK tool execution:

1. The agent decides to call a tool.
2. The tool wrapper creates an action envelope.
3. The wrapper obtains an approval lease.
4. The underlying operation runs only if the lease verifies.
5. The wrapper records an outcome receipt.

The example uses a local mock reviewer. Production users can replace it with OSuite Studio, an OSuite MCP app, or a customer policy service.

Install optional dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
pip install openai-agents
python main.py
```

The important part is not the model call. It is the tool boundary.
