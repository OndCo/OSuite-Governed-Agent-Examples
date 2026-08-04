# LlamaIndex Governed Tool Boundary

This example shows the OSuite-side pattern for placing an action-bound governance checkpoint inside a LlamaIndex agent tool.

The upstream LlamaIndex maintainers reviewed the notebook version and said the idea was cool, but not something that belongs in their official docs. That is a reasonable boundary for a large framework, so this folder keeps the pattern here as an external reference example.

## What it demonstrates

```text
FunctionAgent plans tool call
  -> tool wrapper creates action envelope
  -> checkpoint reviews action hash
  -> approved action executes
  -> paused or denied action stops before side effect
  -> outcome remains tied to the action hash
```

The important part is placement. The checkpoint lives inside the tool function, directly before the side effect, instead of relying only on a prompt instruction or a post-hoc trace.

## Run the local example

The local example uses only the Python standard library.

```bash
python3 examples/llamaindex/guarded_tool.py
```

Expected output:

```json
{
  "status": "completed",
  "decision": "approved",
  "action_hash": "sha256:..."
}
{
  "status": "pending_approval",
  "decision": "requires_approval",
  "action_hash": "sha256:..."
}
{
  "status": "blocked",
  "decision": "denied",
  "action_hash": "sha256:..."
}
```

## Use the same wrapper as a LlamaIndex tool

Install LlamaIndex only when you want to run the agent version:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install llama-index llama-index-llms-openai
```

Then expose `guarded_customer_export` as a `FunctionAgent` tool:

```python
from llama_index.core.agent.workflow import FunctionAgent
from llama_index.llms.openai import OpenAI

from guarded_tool import guarded_customer_export

agent = FunctionAgent(
    tools=[guarded_customer_export],
    llm=OpenAI(model="gpt-4o-mini"),
    system_prompt=(
        "You help operators prepare customer-data export actions. "
        "Use the governed export tool whenever an export is requested."
    ),
)

response = await agent.run(
    user_msg=(
        "Export customer cust_123 to ops@example.com. "
        "The requester is agent_session_42."
    )
)
print(str(response))
```

In production, replace `mock_osuite_checkpoint` with OSuite Studio, the OSuite SDK, a customer policy service, or a framework-native approval queue.

## Why this belongs outside upstream docs

Framework docs are usually selective about third-party governance patterns. This example is intentionally kept in the OSuite examples repo so teams can still copy the pattern without asking LlamaIndex to endorse a vendor integration.

The pattern remains framework-neutral:

- the action envelope is plain JSON;
- the hash is deterministic canonical JSON;
- the checkpoint can be OSuite, an internal policy service, or a human approval queue;
- the side effect is blocked unless the action-bound decision allows it.
