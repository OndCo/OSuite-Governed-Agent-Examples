# Install OSuite in Cline

Connect the hosted service using Streamable HTTP. There is no local process, package installation or build.

1. Open Cline's MCP Servers panel. Under Configure, open Configure MCP Servers. Preserve all existing servers and unrelated settings. If an entry called osuite already points elsewhere, stop and ask the operator. Otherwise merge this entry under mcpServers once. The Remote Servers tab also accepts the URL with Streamable HTTP.

```json
{
  "mcpServers": {
    "osuite": {
      "type": "streamableHttp",
      "url": "https://studio.osuite.ai/api/connectors/osuite/mcp",
      "disabled": false,
      "autoApprove": []
    }
  }
}
```

2. Refresh the list and verify that OSuite exposes review_planned_work and check_if_approved. Leave automatic tool approval off. If the user chooses to connect a workspace, have them complete OAuth in their own browser with the intended workspace. Use osuite.runtime.write for reviews and outcomes. Never ask for a key, password or token in chat. If authorization is unavailable, stop and report the error to the operator.
3. With permission, test the read-only summarize_runtime_exposure tool in a test workspace. Tool discovery alone cannot confirm access. Stop on an authorization error. Do not create an action, approve a request or send a payment during setup.
4. Report whether discovery and authorized access each succeeded. To uninstall, remove only the osuite entry and revoke the grant in the workspace.
