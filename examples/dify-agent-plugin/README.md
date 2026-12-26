# OSuite Governed Agent for Dify

Select **OSuite Governed Agent** once in an Agent node. From then on, the strategy sends each configured tool call to OSuite for review before it runs and records the reported outcome. The user can simply ask “Send Ana the draft.” Neither the prompt nor the model needs to mention OSuite.

## Install

1. In the Dify workspace, install **OSuite** 0.1.1 from Marketplace and authorize it under **Tools → OSuite**. Check that it points to the intended Studio workspace. The strategy uses the credentials saved there.
2. In **Plugins**, install **OSuite Governed Agent** from Marketplace. Allow tool, LLM and plugin storage access.
3. In the **Agent** node, select **OSuite Governed Agent**, choose a function-calling model and add the business tools with unique names. Set the instruction and query. You can also bind files, history, an allowed tool list and the iteration limit. Leave the OSuite review, check and record tools out of the model's tool list.

## When the agent stops

- **Waiting for approval.** The reply names the tool, explains why it stopped and links to the action in OSuite Studio. Remaining calls in the batch are dropped. Send any message in the same conversation to check the original action. While it waits, the model stays idle. If Dify supplies no app or conversation ID, run again after approval.
- **Denied or expired.** The tool stays idle. On a later check, the strategy clears a denied or expired request and tells the model what happened. A blocked, cancelled, simulated or already concluded action also stops execution.
- **No verifiable permission.** Missing authorization, an unavailable plugin, a mismatched action ID, incomplete or contradictory replies, and storage errors stop dispatch. Check the workspace configuration and the action in Studio.
- **Changed configuration or interrupted execution.** The strategy needs the original tool, credential ID and exact inputs to resume. Keep secrets in Dify's tool configuration. If a previous attempt started and no result is available, verify the effect in the target system before taking further steps.
- **Timeout or lost connection.** The node reports an unconfirmed outcome and leaves the OSuite action open for inspection. If recording a known result fails, the user sees a warning and the model still receives the tool result.

Unknown tools, invalid calls and the iteration limit also stop dispatch. With a limit of one the node returns tool results directly. With higher limits the last round is reserved for the answer.

## Scope

Review applies on connected tool paths in this Agent node. Other workflow nodes, calls made inside a downstream tool and services outside the node are outside its scope. Completion means the tool returned normally. The strategy does not independently verify changes in the target system.

Use one governed node per app and conversation and serialize messages for that conversation. The plugin checks a persistent start marker and rejects overlapping turns in one worker. Dify KV offers no atomic claim across workers. For recovery details and retention, see [Privacy](PRIVACY.md).

## Development

From the plugin directory with Python 3.12 and the SDK in `requirements.txt`, run `PYTHONPATH=. python -m unittest discover -s tests -v`. Build with `dify plugin package . -o ../osuite-agent-0.1.0.difypkg`. The package excludes tests. See [NOTICE](NOTICE) for the upstream strategy and license.

Source code: https://github.com/OndCo/OSuite-Governed-Agent-Examples/tree/main/examples/dify-agent-plugin

Support: support@osuite.ai
