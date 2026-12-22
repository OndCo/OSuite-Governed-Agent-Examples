# OSuite for Dify

OSuite is published by Ond Holdings Inc.

Use OSuite before a Dify step sends data to another service. On connected tool paths, workspace policy can allow one proposed action, deny it or route it for approval. A person reviews pending requests in OSuite Studio. Dify runs the downstream step.

From 0.1.1, connect that step only to a branch where `may_continue` is the boolean `true`. The `approved` field has the same value. Send `ok: false` results to error handling.

## What this plugin provides

- **Review planned work** sends the goal and proposed action to the configured workspace. A direct policy allow can pass without a human vote.
- **Check if approved** checks the status of the original `action_id`. If review is pending, check again after a person decides. Partial votes, expired approvals and simulations do not authorize the action.
- **Record final outcome** sends the reported result, side effects and artifact references. Check `outcome_recorded` and `session_closed` separately. If the write succeeded but the session stayed open, inspect it before retrying.
- **Summarize runtime exposure** reads workspace exposure and readiness scores, agent counts and backlog items.

## Configuration

In Dify, install the plugin and configure provider credentials:

- **OSuite Base URL**: your OSuite Studio endpoint. Use `https://studio.osuite.ai` for OSuite Cloud.
- **OSuite API Key**: a workspace API key from OSuite Studio.
- **Default Agent ID**: a stable identifier for this Dify workflow or agent, for example `dify-governed-workflow`.
- **Default Agent Name**: an optional display name shown in OSuite.
- **Policy Profile ID**: optional. Leave empty to use the workspace or agent default policy profile in OSuite.

## Upgrading to 0.1.1

The provider, tool names and required inputs are unchanged. Review and Check now stop on invalid approvals and request errors. Continue only when `may_continue` (also returned as `approved`) is true. A direct policy allow on a running action can pass without a vote. Otherwise an approval must be current and have enough votes. A simulation requires a live review.

Check's `decision` now reports the verdict of that check. It becomes `allow` once the action may continue. In 0.1.0 it repeated the stored policy decision, so a branch that compares it with `require_approval` should use `may_continue` instead.

Route `ok: false` to error handling. Inspect `stop_reason`, `stop_detail` and the OSuite `code` if present. A false `approval_required` alone is insufficient. For Record, check `outcome_recorded` and `session_closed` separately. If only session closure failed, inspect the session before retrying.

Record now closes the session that Review opened. In 0.1.0 that session stayed open after the outcome was recorded.

## Typical workflow pattern

1. Add **Review planned work** before a Dify step that can affect production systems, external users, sensitive data, or business records.
2. If OSuite returns `approval_required: true`, pause the workflow or route the task to a human approval path.
3. Use **Check if approved** with the returned `action_id` before continuing.
4. After the business step completes, use **Record final outcome** with the same `action_id`.
5. Use **Summarize runtime exposure** for operational dashboards or security review flows.

## Security boundary

Allow outbound access to the configured Studio endpoint. Use HTTPS for production. The provider accepts HTTP for local deployments. Requests use fixed OSuite API paths, a 60-second timeout and no redirects. Workflow inputs cannot select the host. Keep secrets out of action summaries.

The plugin is a governance checkpoint. Dify still owns workflow execution. OSuite records the action, policy decision, approval state, and audit trail.

## Source and support

- OSuite website: https://ond.cc
- OSuite Studio: https://studio.osuite.ai
- Plugin source: https://github.com/OndCo/OSuite-Governed-Agent-Examples/tree/main/examples/dify-plugin
- Contact: support@osuite.ai
