# Supplier payment workflow for n8n

This workflow stops a payment when the supplier's bank account changes after review. A local demo server lets you try it without an account or a real payment system.

![The n8n workflow: describe the payment, get the plan reviewed, wait or stop, then pay once and confirm](supplier-payment.png)

## Run the demo server

Use Python 3.11 or later. No packages are needed.

```bash
git clone https://github.com/OndCo/OSuite-Governed-Agent-Examples.git
cd OSuite-Governed-Agent-Examples/examples/workflow-demo
python3 demo_server.py
```

It answers on `127.0.0.1:18761` only and keeps everything in memory. Run it on the host that runs n8n. If n8n is in a container, start the server in the same network namespace.

The server stands in for OSuite and for the payment system. It approves every synthetic request, makes no payment and issues no real receipt.

## Import the workflow

1. On self-hosted n8n, [install](https://docs.n8n.io/integrations/community-nodes/installation/) the community node [`n8n-nodes-osuite`](https://www.npmjs.com/package/n8n-nodes-osuite) 0.1.6. The workflow was tested with n8n 2.50.17.
2. Import [`supplier-payment.n8n.json`](supplier-payment.n8n.json).
3. Create an OSuite API credential with base URL `http://127.0.0.1:18761` and the demo key `OSUITE_API_KEY`. Select it on the three OSuite nodes.
4. Run the workflow.

## Try each path

| Change | What happens |
| --- | --- |
| None | The payment is approved and sent once. |
| Set `payment_account_ending` to `9902` | The run stops and names the changed field. |
| Turn on `simulate_lost_reply` | The reply is lost after the payment. The workflow looks it up by ID and does not send it again. |
| Start the server with `--approve-after 3` | The workflow waits 30 seconds between checks and pays after the third. |
| Start the server with `--deny` | The run stops with the reviewer's decision. |

To review real payments, point the credential at your OSuite workspace. Use a payment API that accepts an idempotency key and supports lookup by ID.

`scenarios.py` holds five more synthetic requests with fixed IDs for testing other workflows against the server.
