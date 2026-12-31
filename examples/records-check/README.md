# Check company records before an action

An amount limit can tell you how much an agent wants to credit. The returns desk also needs to know whether the crates came back and whether the renter still wants store credit. This kit checks those facts in your records. It returns `allow` when the records support the action or `require_approval` with a reason for a reviewer.

## 1. Try the returns desk example

Use Node 24 from this directory. No packages are needed. Read [the five rules](example/policy.md) alongside [the records](example/records.json). Run this example, then try changing `2500` to `2499`.

```sh
node --input-type=module <<'JS'
import { check, readRecords } from './example/check.mjs'
console.log(await check({
  action: 'issue_credit',
  arguments: { return_id: 'RT-18', hire_id: 'HQ-42', crates: 5, cents: 2500 },
  events: await readRecords(),
  now: '2026-06-06T15:00:00Z'
}))
JS
```

## 2. Connect your records

Give your coding tool [the full prompt](PROMPT.md), your written rules, sample records and the action's argument names and types. Say what each record type means and who enters it. The tool will ask about anything the records don't settle, and those actions go to a reviewer until you answer. Review which records prove each rule. Replace the example file reader with a fresh, read-only lookup. Include completed actions and withdrawals. A failed lookup must raise an error.

## 3. Connect Studio

Start with `node server.mjs ./example/check.mjs` or use the path to your own module. Set `OSUITE_CHECK_SECRET` to the signing secret of your workspace. The port defaults to 3000. Set `PORT` to change it.

To get the secret, sign in to Studio as an owner or admin, add the rule below, open it under **Rules** and choose **Generate secret**. Studio shows it once. After you rotate it, Studio signs with the old and the new secret for 24 hours, so change this setting and restart the server within that time.

Put the server behind a public HTTPS endpoint reachable by Studio. Keep the signed body and headers intact. The server accepts up to 256 KiB per request. Use a `webhook_check` policy like this one, replacing the URL and fields with yours.

```json
{
  "name": "Check the crate return",
  "policy_type": "webhook_check",
  "rules": {
    "url": "https://returns.example.com/check",
    "action_types": ["issue_credit"],
    "argument_allowlist": ["return_id", "hire_id", "crates", "cents"],
    "timeout_ms": 5000,
    "on_timeout": "block"
  }
}
```

Studio sends only available top-level fields listed in `argument_allowlist`. Without it, Studio omits `context.arguments`. Use simple values and list every field the check needs. Studio can screen sensitive values. The server matches `context.action_type` to the action name.

Studio calls this endpoint before execution and may call again during approval. Other Studio rules still apply. By default Studio blocks the action if the endpoint is unreachable or times out. The check's two-second timer starts after the records arrive. Give the lookup its own deadline and leave room for network delays within Studio's timeout.

## What stays with you

The check cannot tell when the source records are wrong or see actions that bypass it. It does not replace human approval. Two requests can read the same records before either finishes. Have the system that issues credit enforce one posting per return and the hire limit when it writes the credit.
