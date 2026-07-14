import { createHash, randomUUID } from "node:crypto";

export const ACTION_ENVELOPE_SCHEMA_VERSION = "osuite.action_envelope.v1";
export const APPROVAL_LEASE_SCHEMA_VERSION = "osuite.approval_lease.v1";
export const OUTCOME_RECEIPT_SCHEMA_VERSION = "osuite.outcome_receipt.v1";
export const PROOF_BUNDLE_SCHEMA_VERSION = "osuite.proof_bundle.v1";

export function canonicalizeAction(value) {
  return JSON.stringify(sortValue(value));
}

export function sha256(value) {
  return `sha256:${createHash("sha256").update(String(value)).digest("hex")}`;
}

export function createActionEnvelope({ actor, runtime, action, policy, evidence = [], metadata = {} }) {
  requireObject(actor, "actor");
  requireObject(runtime, "runtime");
  requireObject(action, "action");
  requireObject(policy, "policy");

  const normalized = {
    schema_version: ACTION_ENVELOPE_SCHEMA_VERSION,
    actor,
    runtime,
    action,
    policy,
    evidence,
    metadata
  };

  return {
    ...normalized,
    action_hash: sha256(canonicalizeAction(normalized))
  };
}

export function createApprovalLease({
  envelope,
  reviewer,
  decision,
  ttl_seconds = 300,
  reason = "Reference reviewer decision",
  issued_at = new Date().toISOString()
}) {
  requireObject(envelope, "envelope");
  requireObject(reviewer, "reviewer");
  if (!["approved", "denied", "requires_approval"].includes(decision)) {
    throw new Error("decision must be approved, denied, or requires_approval");
  }

  const expires_at = new Date(new Date(issued_at).getTime() + ttl_seconds * 1000).toISOString();
  const lease = {
    schema_version: APPROVAL_LEASE_SCHEMA_VERSION,
    lease_id: `lease_${randomUUID()}`,
    action_hash: envelope.action_hash,
    decision,
    reviewer,
    reason,
    issued_at,
    expires_at,
    ttl_seconds
  };

  return {
    ...lease,
    lease_hash: sha256(canonicalizeAction(lease))
  };
}

export function verifyApprovalLease({ lease, envelope, now = new Date() }) {
  requireObject(lease, "lease");
  requireObject(envelope, "envelope");

  if (lease.action_hash !== envelope.action_hash) {
    return { valid: false, reason: "lease_action_hash_mismatch" };
  }

  if (lease.decision !== "approved") {
    return { valid: false, reason: `lease_decision_${lease.decision}` };
  }

  if (new Date(lease.expires_at).getTime() < new Date(now).getTime()) {
    return { valid: false, reason: "lease_expired" };
  }

  return { valid: true, reason: "lease_valid" };
}

export function createOutcomeReceipt({ envelope, lease, status, summary, observed_at = new Date().toISOString() }) {
  requireObject(envelope, "envelope");
  requireObject(lease, "lease");
  if (!["completed", "failed", "skipped", "blocked"].includes(status)) {
    throw new Error("status must be completed, failed, skipped, or blocked");
  }

  const receipt = {
    schema_version: OUTCOME_RECEIPT_SCHEMA_VERSION,
    outcome_id: `outcome_${randomUUID()}`,
    action_hash: envelope.action_hash,
    lease_hash: lease.lease_hash,
    status,
    summary,
    observed_at
  };

  return {
    ...receipt,
    outcome_hash: sha256(canonicalizeAction(receipt))
  };
}

export function createProofBundle({ envelope, lease, outcome, external_verifier_refs = [] }) {
  requireObject(envelope, "envelope");
  requireObject(lease, "lease");
  requireObject(outcome, "outcome");

  const bundle = {
    schema_version: PROOF_BUNDLE_SCHEMA_VERSION,
    bundle_id: `proof_${randomUUID()}`,
    envelope,
    approval_lease: lease,
    outcome,
    external_verifier_refs
  };

  return {
    ...bundle,
    proof_hash: sha256(
      canonicalizeAction({
        schema_version: bundle.schema_version,
        envelope_hash: envelope.action_hash,
        lease_hash: lease.lease_hash,
        outcome_hash: outcome.outcome_hash,
        external_verifier_refs
      })
    )
  };
}

export function createMockReviewer({ mode = "local", allow_kinds = [] } = {}) {
  return {
    mode,
    review(envelope) {
      requireObject(envelope, "envelope");
      const effects = envelope.action?.effects || [];
      const isReadOnly = effects.includes("read_only") && !effects.some((effect) => effect.includes("write"));
      const explicitlyAllowed = allow_kinds.includes(envelope.action?.kind);
      const verdict = isReadOnly || explicitlyAllowed ? "approved" : "requires_approval";
      return {
        verdict,
        reason:
          verdict === "approved"
            ? "Reference reviewer allows read-only or explicitly allowlisted action kinds."
            : "Reference reviewer requires a bounded approval lease for this action kind.",
        reviewer: { id: "system:mock-reviewer", type: "system" }
      };
    }
  };
}

export function projectShellCommand(command) {
  const trimmed = String(command || "").trim();
  const lower = trimmed.toLowerCase();

  if (/^git\s+push(\s|$)/.test(lower)) {
    return {
      kind: "source_control.push",
      command: trimmed,
      targets: [{ type: "git.remote", value: inferGitRemote(trimmed) }],
      effects: ["code_publication"],
      risk_hint: "external_write"
    };
  }

  if (/^curl\s+/.test(lower) && /(\s-x\s+(post|put|patch|delete)|--request\s+(post|put|patch|delete)|\s-d\s|--data)/i.test(trimmed)) {
    return {
      kind: "network.egress",
      command: trimmed,
      targets: [{ type: "url", value: inferUrl(trimmed) }],
      effects: ["external_communication"],
      risk_hint: "external_write"
    };
  }

  if (/^(ls|pwd|cat|grep|rg|find|git\s+status|git\s+diff)(\s|$)/.test(lower)) {
    return {
      kind: "observation.read",
      command: trimmed,
      targets: [{ type: "workspace", value: "." }],
      effects: ["read_only"],
      risk_hint: "low"
    };
  }

  if (/^(npm|pnpm|yarn)\s+(test|run\s+test|run\s+lint|run\s+build)(\s|$)/.test(lower)) {
    return {
      kind: "verification.run",
      command: trimmed,
      targets: [{ type: "workspace", value: "." }],
      effects: ["read_only", "compute"],
      risk_hint: "low"
    };
  }

  return {
    kind: "runtime.command",
    command: trimmed,
    targets: [{ type: "runtime", value: "shell" }],
    effects: ["unknown"],
    risk_hint: "unknown"
  };
}

function sortValue(value) {
  if (Array.isArray(value)) {
    return value.map(sortValue);
  }
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).sort(([a], [b]) => a.localeCompare(b)).map(([key, val]) => [key, sortValue(val)]));
  }
  return value;
}

function requireObject(value, name) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new Error(`${name} must be an object`);
  }
}

function inferGitRemote(command) {
  const parts = command.split(/\s+/);
  const remote = parts[2] || "origin";
  const branch = parts[3] || "unknown";
  return branch === "unknown" ? remote : `${remote}/${branch}`;
}

function inferUrl(command) {
  const match = command.match(/https?:\/\/[^\s'"]+/);
  return match ? match[0] : "unknown";
}
