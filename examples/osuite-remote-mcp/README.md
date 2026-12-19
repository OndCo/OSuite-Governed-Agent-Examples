# OSuite remote MCP server

A supplier approved for account ending 4417 now has a proposed destination ending 9902. Stop before sending it. OSuite lets a team review a proposed tool call, route it for approval and keep tamper-evident receipts on connected tool paths.

## Install in Cline

Follow [the installation steps](llms-install.md) or merge [config.json](config.json) into your MCP settings. Use Streamable HTTP at `https://studio.osuite.ai/api/connectors/osuite/mcp`. OSuite hosts the server. This directory contains public setup files. The neighboring mock MCP example runs separately.

## Access

An authorized OSuite workspace is required for tool calls. Use browser OAuth with PKCE. The connector supports client ID metadata documents. The read scope is `osuite.runtime.read`. The `osuite.runtime.write` scope also permits reads. Keep secret values in the client's credential store. Workspace API keys for the separate Studio API do not belong in this MCP configuration.

## Tools

|Tool|When to use it|
|---|---|
|review_planned_work|Submit the goal, proposed action and exact tool input. Save the action ID and review URL.|
|check_if_approved|Check that same ID. Stop on pending, expiry, denial, an error or any value other than an explicit positive decision.|
|record_final_outcome|Report one confirmed outcome. Check recording and session closure separately.|
|open_audit_record|Read replay and verification links and available receipt details.|
|summarize_runtime_exposure|Inspect connected agent and runtime coverage.|

## Examples

|Review|Stop if changed to|
|---|---|
|Supplier payment details · 4417|9902|
|Access change · reader|admin|
|Data export · company vault|personal bucket|
|Production release · v1.4.2 to staging|production|
|Coding agent settings · one formatting change|disable guardrail hooks|

For an approved supplier update, the caller must bind the stored arguments and persist a single dispatch claim. Send only that update. If a reply is lost, look up the same operation at the supplier system. Report success only after the target confirms it. Never resend an uncertain write. The connector reviews work and records client reports. It cannot intercept tools outside the connected path.

## Troubleshooting and support

A visible tool list proves discovery only. On 401, check authorization and scopes. On 403, check client compatibility and workspace permissions. Stop on client registration failure and contact support. Keep credentials and personal data out of prompts, receipts and support reports.

[Client configuration](https://docs.cline.bot/mcp/mcp-overview) · [Resource metadata](https://studio.osuite.ai/.well-known/oauth-protected-resource/osuite-mcp) · [Privacy](https://osuite.ai/privacy) · [Support](mailto:support@osuite.ai)
