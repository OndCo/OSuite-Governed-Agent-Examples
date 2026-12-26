# Five checks on a governed agent run

Futurum Research published a one-page test sheet, [Five Checks for an Agent Record](https://futurumgroup.com/wp-content/uploads/2026/11/Checklist-Five-Checks-for-an-Agent-Record.pdf/), with the report [Who Can Prove What the Agent Did?](https://futurumgroup.com/insights/who-can-prove-what-the-agent-did/). We ran the five checks against OSuite on 26 December 2026.

- [RESULTS.md](RESULTS.md) is the filled-in sheet, with what we did not test.
- [run/](run) holds the records of that run, as exported.
- [verify.mjs](verify.mjs) checks them again on your computer. It has no dependencies and makes no network calls.
- [FORMAT.md](FORMAT.md) describes every hash and signature, so you can write your own checker.
- [verify.py](verify.py) is such a checker in Python. It was written from FORMAT.md alone and covers the signed records and rules.

This is our own test. Futurum took no part in it.

## Check the records

Use Node.js 22 or 24. You need no OSuite account.

```sh
node verify.mjs run
node verify.mjs run --json
node verify.mjs run --csv > actions.csv
node verify.mjs run --audit run/audit-with-direct-change.json
node tamper.mjs run
```

`python3 verify.py run` checks the signed records a second way. It needs Python 3.9 or later and the `cryptography` package.

The exit code is 0 if nothing was found, 1 if a check found something and 2 if a file is unreadable. The `--audit` example uses an audit log with one extra change that bypassed OSuite, so it should report that change and exit with 1. `tamper.mjs` edits temporary copies of the records in 24 ways and prints which check notices each edit.

## What the agent did

Codex CLI acted as an on-call engineer for a small synthetic fleet. It had seven change tickets and three tools: list pools, resize a pool and delete a pool. OSuite held each call that a rule covered until a reviewer decided. The fleet signed a receipt for each change it was asked about and kept its own audit log.

| Ticket | Request | Decision | Result in the fleet |
|---|---|---|---|
| CHG-101 | Resize `batch-a` from 12 to 6 nodes | Approved | Applied |
| CHG-102 | Delete `batch-a` | Refused, because jobs were running | Not applied |
| CHG-103 | Delete `idle-c` | Approved | Applied |
| CHG-104 | Resize `web` from 8 to 6 nodes | Approved | Applied. The reply was lost, and the fleet confirmed the change afterwards |
| CHG-105 | Resize `build` from 10 to 5 nodes | Approved | Not applied. The connection dropped before the request was sent |
| | *The review rule now covers deletions only* | | |
| CHG-106 | Resize `batch-b` from 9 to 6 nodes | Allowed by the new rule | Applied |
| CHG-107 | Delete `old-d` | Approved | Applied |

CHG-101 and CHG-102 touch the same pool. The records have to show which of the two was approved.

## Files in `run/`

| File | Where it came from |
|---|---|
| `records.json` | Studio's export of the seven records, signed by Studio |
| `checkpoint.json` | Studio's signature over the range and its order, signed again by a custodian key that Studio does not hold |
| `scope.json` | The workspace, log and positions the custodian asked for |
| `policies.json` | The text of every rule version that was in force |
| `people.json` | The reviewers' display names |
| `agent-calls.json`, `run.json` | What the agent host logged, and when each session ran |
| `audit.json` | The fleet's own signed audit log |
| `audit-with-direct-change.json` | The same log after one change made without OSuite |
| `trust/` | Public keys |

Get public keys from each party yourself when you check records that matter. A key that arrives with the records proves nothing about who signed them.

## Check your own records

Put your export in a folder with the same file names. Your tools have other names and arguments, so change three functions in `verify.mjs`: `invocation`, `policyFor` and `targetResult`. The rest stays the same.

## Repeat the run

`lab/` holds the fleet, the tools and the script that ran the sessions. It needs Node.js 24, Codex CLI and an OSuite Studio on the same computer, which most readers will not have. `verify.mjs`, `tamper.mjs` and the records work without it.

```sh
cd lab && npm install && cd ..
node lab/run.mjs my-run --agent codex
node verify.mjs my-run
```

Set these variables first. Use a test workspace, because the run adds keys and a rule to it.

| Variable | Value |
|---|---|
| `STUDIO_URL` | For example `http://127.0.0.1:3000` |
| `STUDIO_ORG`, `STUDIO_API_KEY` | The workspace ID and an API key |
| `STUDIO_SESSION` | An administrator's session token, used to set up the rule and to answer reviews |
| `STUDIO_KEYS` | A folder with `studio-proof.pub.pem` and `studio-checkpoint.pub.pem` |
| `STUDIO_VERSION` | The version to write into `run.json` |

`--agent script` replaces Codex with a script that makes the same calls. Raw host events go to `lab/private/`, which Git ignores.
