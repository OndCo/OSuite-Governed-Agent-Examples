# Verify the approval before you pay

A bank, a payment provider or a treasury system receives a signed payment instruction. The signature shows which company sent it. It does not show that a person approved this payment.

With this example, the system that moves the money checks that itself. The instruction carries an approval record signed by OSuite Studio. The receiving system verifies the record offline and pays only what was approved.

- [verify-approval.mjs](verify-approval.mjs) is the check, in about 60 lines. It has no dependencies, makes no network calls and contains no OSuite code.
- [check.mjs](check.mjs) plays the bank. It runs 16 payments through the check.
- [samples/](samples) holds these payments with approval records exported from a Studio test workspace. The companies and accounts are invented.

## Run it

Use Node.js 20 or later. You need no OSuite account.

```sh
node check.mjs
node --test verify-approval.test.mjs
```

The exit code is 0 if every payment gets the expected answer.

## Why the check belongs here

Suppose an attacker controls the system that creates payments.

| Where the approval happens | What the attacker can do |
|---|---|
| Inside the same system | Skip it, and send the payment directly with the company's key |
| In a separate gateway that holds the key | Nothing without an approval, until the gateway is taken over too |
| In a separate gateway, and the receiver verifies it | Nothing without an approval, even with the gateway and its key |

The receiver relies on two things the attacker does not have: Studio's signing key and the reviewers' sign-in.

## What the check compares

| Check | Answer if it fails |
|---|---|
| There is an approval record | `NO_APPROVAL` |
| Studio signed it, and the public key is the one you stored | `BAD_SIGNATURE` |
| It is a record of a tool call | `WRONG_KIND_OF_RECORD` |
| It belongs to this customer's workspace | `OTHER_CUSTOMER` |
| All approvals that the customer's rules ask for are there, nobody refused, and the payment has not finished | `NOT_FULLY_APPROVED` |
| Enough of the approvers are on your own list for this customer | `NOT_ENOUGH_APPROVERS` |
| The approval covers exactly these payment fields | `OTHER_PAYMENT` |
| The reviewer read the same fields | `REVIEWER_SAW_SOMETHING_ELSE` |
| The last approval is recent | `TOO_OLD` |

Three things are easy to forget:

- **One approval of two is signed too.** The record then has the status `pending_approval`. Look at the status, and do not only look for an approval.
- **The sender writes the text that the reviewer reads.** Compare it with the payment, or a sender can show one account and pay another.
- **A valid approval stays valid when it is sent twice.** Store `approvalId` with a unique constraint, in the same transaction that books the payment. `check.mjs` uses a `Set` for this.

## Send the approval with the payment

The paying side wraps its payment call with `createGovernedTools` from the [`osuite`](https://www.npmjs.com/package/osuite) package. When the call runs, the payment is approved. Fetch its record and send it along:

```js
const response = await fetch(`${studioUrl}/api/proof/export?format=native&action_id=${actionId}`, {
  headers: { "x-api-key": apiKey },
});
const { dsse_envelope: approval } = await response.json();
await sendToBank({ payment, approval });
```

`actionId` is `error.status.actionId` of the `AWAITING_APPROVAL` error that the first call returned. The export needs a plan that includes proof exports. In `describe`, set `input_summary` to the payment fields and nothing else.

## Before you use it

- Get Studio's public key yourself. `/api/proof/keys` of the Studio you trust lists its keys. Take the `Ed25519` key with the role `proof`, and compare its `keyid` over another channel. A key that arrives with a payment proves nothing. The `spki` value works as `studioKey: { key: Buffer.from(spki, "base64"), format: "der", type: "spki" }`.
- Agree on the exact payment fields. The check compares all of them, with their types. An amount of `250000` is not the text `"250000"`.
- Decide on your side who may approve for a customer, and from which amount two people are needed. Then a changed rule in the customer's workspace cannot lower your limit.
- Keep the time limit short. A record shows the state at the moment of the export, so it cannot tell you about an approval that was withdrawn later.

## What it does not show

An approval shows that a named person said yes to these exact fields. It does not show that the decision was right, or that the account belongs to the supplier. Keep your payee checks and payment limits.
