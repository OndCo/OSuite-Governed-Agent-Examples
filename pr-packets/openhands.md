# PR Packet: OpenHands

## Proposed angle

Add a small governed-command skill or security guidance section for high-impact shell and GitHub actions.

## Why maintainers may care

OpenHands agents operate close to source code, terminals, dependency managers, and GitHub workflows. That is where approval drift becomes visible:

- a command is summarized as safe but mutates external state;
- an approval is reused after the command target changes;
- a deployment or PR operation executes without a narrow evidence trail.

## PR posture

Start with an issue or discussion before opening a PR. The first contribution should be tiny and generic.

Do not add an OSuite SDK dependency. Use the phrase "external approval checkpoint" and keep OSuite as one possible implementation.

## Candidate contribution

```text
skills/governed-command.md
```

or a short section in:

```text
skills/security.md
```

## Suggested content shape

```text
For high-impact actions such as git push, package publishing, deployment, credential changes, or external message sending:

1. derive a structured action object from the command;
2. bind approval to the action hash;
3. execute only while the approval is valid;
4. record the outcome after execution.
```

## Suggested title

`Document approval-bound handling for high-impact commands`

## Suggested opening comment

```text
This adds a small security guidance pattern for high-impact agent actions. It is intentionally vendor-neutral: the guidance is to derive a structured action, bind approval to that action, and avoid reusing approval when the target or effect changes.
```
