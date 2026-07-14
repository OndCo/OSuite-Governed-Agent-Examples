# Approval Lease

An approval lease is a bounded authorization attached to one action hash.

It is not a general approval, not a reusable token, and not a standing permission. It answers:

- which action hash was approved;
- who or what reviewed it;
- what decision was made;
- when the lease was issued;
- when it expires;
- whether execution still matches the approved action.

## Why lease language matters

Human approval is often treated as a yes/no flag. Agent systems need stricter semantics because agents retry, delegate, summarize, transform, and call tools across long workflows.

A bounded lease makes the approval narrow:

```text
this actor
this runtime
this action hash
this policy version
this time window
this target scope
```

If any of those properties change, the old lease should not silently apply.

## Reference verification

The core package exposes:

```js
verifyApprovalLease({ lease, envelope })
```

The reference verifier checks:

- lease action hash matches envelope action hash;
- lease decision is approved;
- lease has not expired.

Production systems can add reviewer authority, runtime signature, tenant, policy, and destination checks.
