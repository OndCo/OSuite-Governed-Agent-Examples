# Field Patterns

These patterns are adapted from public OSuite product writing and early deployment lessons. They are intentionally generic and do not include customer names or private deployment data.

## Human oversight is not a control layer

A person being present does not automatically create control. The useful control properties are:

- the reviewer sees a structured action object;
- the reviewer has authority over that action class;
- the decision happens before consequence;
- the approval is bounded to one action;
- evidence can be reconstructed later.

## Approval binds to action, not text

An approval should bind to the canonical action hash. If a wrapper changes the target, effect, policy, or runtime context, the hash changes and the old approval should not apply.

## External verifier checkpoints improve evidence quality

An external verifier can sign a checkpoint over action and evidence hashes before authorization. That makes the proof more challengeable, but it should not replace the customer's governance authority.

## Runtime exposure is the buyer-facing surface

The technical proof object is not the whole product. Security teams need to see:

- which agents are active;
- what systems they can reach;
- which actions are approval-bound;
- where evidence is missing;
- which approvals are bounded or replayable;
- whether exposure is improving.

The examples in this repo are the small primitives under that larger operating model.
