# Local demo server for the OSuite workflow templates

The OSuite templates for n8n and Node-RED use this server so you can try them without an account or a real target system. It answers on `127.0.0.1:18761` only, keeps everything in memory and accepts the literal key `OSUITE_API_KEY`.

It is a stand-in. It approves every synthetic request and issues no real receipts. To review real work, point the same credential at your OSuite workspace.

## Run it

Use Python 3.11 or later. No packages are needed.

```bash
git clone https://github.com/OndCo/OSuite-Governed-Agent-Examples.git
cd OSuite-Governed-Agent-Examples/examples/workflow-demo
python3 demo_server.py
```

Run it on the host that runs the workflow. If n8n or Node-RED is in a container, start the server in the same network namespace.

## The five requests

| Template | Reviewed request | Change that is stopped |
| --- | --- | --- |
| Supplier payment | account ending 4417 | 9902 |
| Access grant | reader | admin |
| Data export | company vault | personal bucket |
| Release | v1.4.2 to staging | production |
| Coding agent settings | formatter width 88 | guardrail hooks turned off |

Each template has three modes. `approved` writes once. `changed` stops before the write. `timeout` loses the reply after the write, then looks the action up by its ID instead of sending it again.
