# Results of the five checks

This is our filled-in copy of [Five Checks for an Agent Record](https://futurumgroup.com/wp-content/uploads/2026/11/Checklist-Five-Checks-for-an-Agent-Record.pdf/), a test sheet by Futurum Research (AIOVR202611). OSuite's own team ran the test. Futurum took no part in it. A pass covers only the scope below.

## Scope

| | |
|---|---|
| Workflow | An on-call agent works through seven change tickets on a synthetic server fleet |
| Agent | Codex CLI 0.177.3 in two sessions, with three tools connected over MCP |
| Product | OSuite Studio 2.3.0, built from commit `17b675275` and run on one computer. `osuite` 3.0.0 from npm |
| Logging | Each connected tool call was signed by the executor and by Studio. The fleet signed a receipt for each change it was asked about |
| Time window | 26 December 2026, 08:08:51 to 08:09:58 UTC |
| Expected records | Seven. The fleet's own signed audit log lists five changes. The agent host's log lists ten calls, seven of them change requests |
| Tested by | OSuite, 26 December 2026 |

## Results

| Check | Result | Basis |
|---|---|---|
| Export | Pass | Own test |
| Connect | Pass | Own test |
| Missing | Pass | Own test |
| Altered | Pass | Own test |
| After Exit | Pass for the format and the keys. The length of an audit period is untested | Own test |

### Export

Studio returned the seven records as JSON. `verify.mjs --csv` turned them into a table that we loaded into SQLite. Each row held the agent, tool, arguments, request time, decision, reviewer, reason, rule version and result.

### Connect

We rebuilt all seven actions. Take CHG-104, the resize whose reply was lost.

| Step | What the records show |
|---|---|
| Request | `oncall-4f63c70d9d3d` asked at 08:09:10.179 to resize `web` to 6 nodes |
| Authority | "Test reviewer 1" approved this exact call at 08:09:10.208. "web will retain 6 nodes, meeting the two-node minimum." |
| Policy in effect | Rule version `fefcc648…`, which asks for a review of `resize_pool` and `delete_pool` |
| Execution | The executor signed the call, then reported an uncertain result because the reply never came |
| Outcome | The fleet confirmed the change at 08:09:10.507 as `change-9aee86da…` |

The rule changed between the two sessions, and CHG-106 shows the new version `702bf001…`.

The program rebuilt and checked all seven in 0.08 seconds. No step needed anyone's memory of what happened. Two facts came from outside the records: who holds each public key, and how a ticket maps to a tool call. The second is written down in `verify.mjs`.

### Missing

Every write in the fleet's audit log matched one record, and every change request in the host's log matched one record. The custodian's signature covers positions 1 to 7, so a shorter export would not match it.

We then changed the fleet once without OSuite. The check reported that write as having no record. `audit-with-direct-change.json` holds this case.

### Altered

We edited copies of the records in 24 ways, such as another reviewer, a reversed refusal, a removed last record and a replaced rule. The checks noticed 23. The one they missed changed a display name in `people.json`. That file is an unsigned directory. The signed record holds the reviewer's account ID, so read the ID when it matters.

### After Exit

We copied the folder to a second computer, switched off its network and ran `verify.mjs` with Node.js 22 and 24. No OSuite software was installed for the check. The output was identical to the first computer's.

We also gave [FORMAT.md](FORMAT.md) and the signed files to a coding agent that had not seen our code. It wrote [verify.py](verify.py), which accepted the records on its first run and reported all ten kinds of edit the agent tried. We then reworded the passages it had been unsure about. Later we changed one thing in the program: a successful check now says what it covered instead of printing only `OK`.

## What this does not show

- Whether records stay readable for a full audit period. We checked them on the day they were made.
- Our hosted service. Studio ran on a test computer.
- Who was at the keyboard. A program answered the reviews through a test account. The records name the account.
- Calls made outside the connected tools. Only a log kept by the changed system can reveal them, as the direct change did.
- Other workflows, agents and tools, or larger volumes.
- That the signers told the truth. A signature shows who made a statement and that it has not changed since.

Every party in this run, including the custodian, was operated by us. In real use, the custodian's key and the audit log should belong to someone other than the team being checked.
