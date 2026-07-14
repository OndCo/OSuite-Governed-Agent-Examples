# PR Packet: OWASP Agentic Security

## Proposed angle

Add "action-bound approval and replayable proof" as a mitigation pattern for agentic workflows.

## Why maintainers may care

Many agent risks become operational only when a skill/tool/action changes external state. A mitigation should not only say "add human review." It should explain what the review binds to.

## Suggested mitigation language

```text
For high-impact agent skills, approvals should bind to a canonical action representation rather than a free-form prompt, UI summary, or raw tool string. The approval should include scope, expiry, policy version, actor, runtime, target, and consequence metadata. Systems should record an outcome receipt and retain enough evidence to replay the decision path after execution.
```

## Example mapping

| Risk | Governed action mitigation |
| --- | --- |
| Indirect prompt injection | Convert tool execution into an action envelope before execution. |
| Excessive agency | Require bounded approval leases for high-impact actions. |
| Tool misuse | Bind approval to action hash, not tool name alone. |
| Audit gaps | Preserve proof bundle and outcome receipt. |
| Long-horizon drift | Include context and evidence refs in the action envelope. |

## PR posture

Contribute as security guidance first. Link this repository as a runnable example only after the mitigation language is accepted.
