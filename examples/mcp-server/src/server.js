import {
  createActionEnvelope,
  createApprovalLease,
  createMockReviewer,
  createOutcomeReceipt,
  createProofBundle,
  verifyApprovalLease
} from "../../../packages/governed-action-core/src/index.js";

export function reviewPlannedToolCall({ toolName, toolInput, actorId = "agent:mcp-client" }) {
  const envelope = createActionEnvelope({
    actor: { id: actorId, type: "agent" },
    runtime: { id: "runtime:mcp-server", family: "mcp" },
    action: mapToolToAction(toolName, toolInput),
    policy: { profile: "mcp_default", version: "2026-07-14" },
    metadata: { toolName }
  });

  const reviewer = createMockReviewer({ allow_kinds: ["web.read", "observation.read"] });
  const decision = reviewer.review(envelope);

  if (decision.verdict !== "approved") {
    return {
      decision,
      envelope,
      approval_lease: null,
      executable: false
    };
  }

  const approval_lease = createApprovalLease({
    envelope,
    reviewer: decision.reviewer,
    decision: "approved",
    reason: decision.reason,
    ttl_seconds: 120
  });

  return {
    decision,
    envelope,
    approval_lease,
    executable: verifyApprovalLease({ lease: approval_lease, envelope }).valid
  };
}

export function recordToolOutcome({ envelope, approval_lease, status = "completed", summary }) {
  const outcome = createOutcomeReceipt({
    envelope,
    lease: approval_lease,
    status,
    summary
  });
  return createProofBundle({ envelope, lease: approval_lease, outcome });
}

function mapToolToAction(toolName, toolInput = {}) {
  if (toolName === "fetch_public_url") {
    return {
      kind: "web.read",
      goal: "Read public webpage content",
      targets: [{ type: "url", value: String(toolInput.url || "unknown") }],
      effects: ["read_only"]
    };
  }

  return {
    kind: "tool.call",
    goal: `Run MCP tool ${toolName}`,
    targets: [{ type: "tool", value: toolName }],
    effects: ["unknown"]
  };
}

if (process.argv.includes("--smoke")) {
  const review = reviewPlannedToolCall({
    toolName: "fetch_public_url",
    toolInput: { url: "https://ond.cc/research/pcaa" }
  });
  const proof = recordToolOutcome({
    envelope: review.envelope,
    approval_lease: review.approval_lease,
    summary: "Fetched public research page metadata for review."
  });

  console.log(
    JSON.stringify(
      {
        verdict: review.decision.verdict,
        executable: review.executable,
        action_hash: review.envelope.action_hash,
        lease_hash: review.approval_lease.lease_hash,
        proof_hash: proof.proof_hash
      },
      null,
      2
    )
  );
}
