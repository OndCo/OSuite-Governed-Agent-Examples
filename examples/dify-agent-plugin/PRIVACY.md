# OSuite Governed Agent privacy

Ond Holdings Inc. provides this Dify strategy. The administrator selects the model, tools and OSuite workspace.

## What the strategy sends

- The selected model receives the instruction, history, query, supported image inputs, tool schemas and tool observations. After approval it can see the saved public arguments and the tool result. Each selected tool receives its execution arguments through Dify, including required runtime values. Dify resolves the tool credential by ID.
- For review, the installed OSuite plugin receives up to 500 characters of the current query, the tool and provider names, the proposed call with filtered arguments, a workflow category and a fixed risk hint of 50. Checks send the original action ID. Reports send the ID, a completed or failed status and a short summary naming the tool. OSuite keeps its own records under the workspace retention settings.
- The strategy does not request the OSuite key. It excludes recognized credential fields and Dify secret inputs from review and saved parameters. It does not attach the full conversation, image inputs, raw tool results or exception text to OSuite reviews or reports. Dify strategy logs contain the stage, tool name, decision, action ID when available and timing.

Free text, file references and ordinary arguments may contain personal or confidential data. Field filtering cannot identify all sensitive content. Keep credentials out of prompts and business fields. Dify, the selected model, tools and OSuite each have their own data handling and retention settings.

## What persists in Dify

When approval is pending, the plugin stores one record in workspace plugin KV under the app and conversation IDs. It contains the action ID, provider and provider type, tool name, credential ID, complete non-secret arguments, a comparison digest of the call including private inputs and the execution phase. Starting a resumed call adds an attempt ID. The digest checks equality and should be treated as sensitive. The strategy reconstructs omitted inputs from the current Dify configuration only if the complete call matches. A secret supplied only by the model can prevent automatic recovery.

The strategy deletes the record after a definitive stop on recheck or a known execution result, including when outcome reporting fails. A pending decision, unavailable check, changed configuration, interrupted attempt, uncertain result or failed deletion can leave the record in place. There is no automatic time-based cleanup. An administrator should reconcile unresolved actions with the target system and arrange for stale state removal before retrying. Without both IDs, the strategy saves no record. It keeps no local database.

Contact support@osuite.ai for privacy or recovery questions.
