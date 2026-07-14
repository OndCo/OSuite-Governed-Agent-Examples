import assert from "node:assert/strict";
import { test } from "node:test";

import {
  canonicalizeAction,
  createActionEnvelope,
  createApprovalLease,
  createMockReviewer,
  createOutcomeReceipt,
  createProofBundle,
  projectShellCommand,
  verifyApprovalLease
} from "../src/index.js";

test("creates a stable action envelope hash from canonical action content", () => {
  const first = createActionEnvelope({
    actor: { id: "agent:codex", type: "agent" },
    runtime: { id: "runtime:local-shell", family: "shell" },
    action: {
      kind: "source_control.push",
      goal: "Publish reviewed changes",
      command: "git push origin main",
      targets: [{ type: "git.remote", value: "origin/main" }],
      effects: ["code_publication"]
    },
    policy: { profile: "deployment_protected", version: "2026-07-14" }
  });
  const second = createActionEnvelope({
    policy: { version: "2026-07-14", profile: "deployment_protected" },
    action: {
      effects: ["code_publication"],
      targets: [{ value: "origin/main", type: "git.remote" }],
      command: "git push origin main",
      goal: "Publish reviewed changes",
      kind: "source_control.push"
    },
    runtime: { family: "shell", id: "runtime:local-shell" },
    actor: { type: "agent", id: "agent:codex" }
  });

  assert.equal(first.action_hash, second.action_hash);
  assert.match(first.action_hash, /^sha256:[a-f0-9]{64}$/);
  assert.equal(first.schema_version, "osuite.action_envelope.v1");
});

test("approval lease is bound to the exact action hash and cannot be reused", () => {
  const envelope = createActionEnvelope({
    actor: { id: "agent:codex", type: "agent" },
    runtime: { id: "runtime:local-shell", family: "shell" },
    action: {
      kind: "file.write",
      goal: "Update generated report",
      targets: [{ type: "file", value: "report.md" }],
      effects: ["filesystem_write"]
    },
    policy: { profile: "operator_review", version: "2026-07-14" }
  });

  const lease = createApprovalLease({
    envelope,
    reviewer: { id: "user:operator", type: "human" },
    decision: "approved",
    ttl_seconds: 300
  });

  assert.equal(verifyApprovalLease({ lease, envelope }).valid, true);
  assert.equal(
    verifyApprovalLease({
      lease,
      envelope: { ...envelope, action_hash: "sha256:" + "0".repeat(64) }
    }).valid,
    false
  );
});

test("mock reviewer returns approval only for low-risk or read-only actions", () => {
  const reviewer = createMockReviewer({
    mode: "local",
    allow_kinds: ["observation.read", "web.read"]
  });
  const readEnvelope = createActionEnvelope({
    actor: { id: "agent:chatgpt", type: "agent" },
    runtime: { id: "runtime:mcp", family: "mcp" },
    action: {
      kind: "web.read",
      goal: "Summarize a public page",
      targets: [{ type: "url", value: "https://example.com" }],
      effects: ["read_only"]
    },
    policy: { profile: "research_readonly", version: "2026-07-14" }
  });
  const writeEnvelope = createActionEnvelope({
    actor: { id: "agent:chatgpt", type: "agent" },
    runtime: { id: "runtime:mcp", family: "mcp" },
    action: {
      kind: "message.send",
      goal: "Send customer email",
      targets: [{ type: "email", value: "customer@example.com" }],
      effects: ["external_communication"]
    },
    policy: { profile: "customer_comms", version: "2026-07-14" }
  });

  assert.equal(reviewer.review(readEnvelope).verdict, "approved");
  assert.equal(reviewer.review(writeEnvelope).verdict, "requires_approval");
});

test("outcome receipt and proof bundle preserve the decision chain", () => {
  const envelope = createActionEnvelope({
    actor: { id: "agent:codex", type: "agent" },
    runtime: { id: "runtime:local-shell", family: "shell" },
    action: {
      kind: "test.run",
      goal: "Run unit tests",
      command: "npm test",
      targets: [{ type: "workspace", value: "." }],
      effects: ["read_only", "compute"]
    },
    policy: { profile: "engineering_default", version: "2026-07-14" }
  });
  const lease = createApprovalLease({
    envelope,
    reviewer: { id: "system:mock-reviewer", type: "system" },
    decision: "approved",
    ttl_seconds: 60
  });
  const outcome = createOutcomeReceipt({
    envelope,
    lease,
    status: "completed",
    summary: "Tests completed without mutating production systems."
  });
  const proof = createProofBundle({ envelope, lease, outcome });

  assert.equal(proof.schema_version, "osuite.proof_bundle.v1");
  assert.equal(proof.envelope.action_hash, envelope.action_hash);
  assert.equal(proof.approval_lease.lease_hash, lease.lease_hash);
  assert.equal(proof.outcome.outcome_hash, outcome.outcome_hash);
});

test("CAVA-lite shell projection classifies common agent actions", () => {
  const push = projectShellCommand("git push origin main");
  const curlUpload = projectShellCommand("curl -X POST https://api.example.com/upload -d @report.json");
  const ls = projectShellCommand("ls -la");

  assert.equal(push.kind, "source_control.push");
  assert.deepEqual(push.effects, ["code_publication"]);
  assert.equal(curlUpload.kind, "network.egress");
  assert.equal(curlUpload.risk_hint, "external_write");
  assert.equal(ls.kind, "observation.read");
});

test("canonicalizeAction removes object ordering noise", () => {
  assert.equal(
    canonicalizeAction({ b: 2, a: { d: 4, c: 3 } }),
    canonicalizeAction({ a: { c: 3, d: 4 }, b: 2 })
  );
});
