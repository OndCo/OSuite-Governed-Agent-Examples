# OpenHands Governed Command Pattern

This is a draft packet for an OpenHands issue or PR.

OpenHands agents can touch code, package managers, terminals, GitHub, and deployment paths. The useful contribution is not an OSuite-specific integration. It is a small safety pattern for high-impact commands:

```text
derive action -> review action hash -> execute only with a valid lease -> record outcome
```

## Candidate skill text

```markdown
## Approval-bound high-impact actions

Before running high-impact commands such as `git push`, publishing packages, deploying services, sending external messages, changing credentials, or modifying production configuration:

1. Derive a structured action object from the command, target, expected effect, actor, runtime, and policy context.
2. Bind any approval to the derived action hash, not to a free-form summary.
3. Execute only while the approval is valid for that exact action.
4. If the command changes target or effect, request a new approval.
5. Record the final outcome after execution or blocking.
```

## Why issue-first

OpenHands is an active agent product with its own behavior conventions. A tiny discussion or issue is less likely to be treated as a drive-by vendor PR. If maintainers want it, the patch can be limited to `skills/security.md` or a new small skill.

