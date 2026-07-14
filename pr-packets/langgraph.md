# PR Packet: LangGraph

## Proposed angle

Add an action-bound approval checkpoint example for LangGraph.

## Why maintainers may care

LangGraph already supports stateful workflows and human-in-the-loop interrupts. This example strengthens the review object: the interrupt should be over a canonical action envelope, and continuation should require a bounded approval lease.

The useful distinction is:

```text
review a prompt summary       weak
review a graph state object   better
review a canonical action     strongest
```

The example should keep LangGraph's existing interrupt model intact. The contribution only changes what gets reviewed and what must be present before the graph resumes.

## Example graph

```text
plan_action
  -> governance_checkpoint
  -> execute_or_stop
  -> outcome_receipt
```

## PR posture

Frame this as a precise human-in-the-loop pattern, not as a replacement for LangGraph interrupts.

Do not require OSuite credentials. Use a local mock reviewer and explain that teams can replace it with their own policy engine, approval queue, or OSuite Studio.

## Candidate files

- `docs/docs/how-tos/human_in_the_loop/action_bound_approval.ipynb`
- or `examples/human_in_the_loop/action_bound_approval.py`

The final path should follow whatever examples location LangGraph maintainers currently prefer.

## Acceptance notes

- Keep the example short.
- Use LangGraph terms: state, interrupt, resume, checkpoint.
- Show the denial path.
- Show that a lease cannot be reused against a different `action_hash`.

## Suggested title

`Add action-bound approval checkpoint example`

## Suggested opening comment

```text
This PR adds a small human-in-the-loop example where approval is bound to a canonical action envelope instead of a free-form text summary.

The example uses a local mock reviewer and does not require any external service. The main point is the pattern: before a graph resumes into a side-effecting tool, the reviewed object has a stable action hash and the resume path requires a bounded approval lease for that exact hash.
```
