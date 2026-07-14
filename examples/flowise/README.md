# Flowise Governance Checkpoint Pattern

This folder defines a no-code friendly contribution shape for Flowise.

Flowise users often compose agent workflows visually. A governance checkpoint should therefore look like a normal Flowise tool/node:

```text
Agent Plan
  -> Governance Checkpoint
  -> Approved Tool Path
  -> Outcome Record
```

## Node behavior

The node receives a planned action and returns one of three outcomes:

| Outcome | Meaning |
| --- | --- |
| `approved` | The planned action can continue under the returned approval lease. |
| `requires_approval` | The workflow should pause or route to a human approval step. |
| `denied` | The workflow should stop or route to an exception path. |

## Configuration fields

```json
{
  "policyProfile": "enterprise_default",
  "actionKind": "message.send",
  "actionGoal": "Send a customer-facing message",
  "targetType": "customer",
  "targetValue": "{{customer.email}}",
  "effects": ["external_communication"],
  "reviewerMode": "mock | webhook | osuite",
  "reviewerWebhookUrl": "",
  "failClosed": true
}
```

## Upstream strategy

Start with a generic `GovernanceCheckpoint` node or example chatflow. If maintainers prefer not to add a new node, submit an example showing how to use a Custom Tool or HTTP Request node to call an external approval checkpoint before write-capable tools.

