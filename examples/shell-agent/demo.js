import {
  createActionEnvelope,
  createApprovalLease,
  createMockReviewer,
  projectShellCommand,
  verifyApprovalLease
} from "../../packages/governed-action-core/src/index.js";

const commands = ["ls -la", "npm test", "git push origin main"];
const reviewer = createMockReviewer({
  allow_kinds: ["observation.read", "verification.run"]
});

for (const command of commands) {
  const projected = projectShellCommand(command);
  const envelope = createActionEnvelope({
    actor: { id: "agent:local-shell", type: "agent" },
    runtime: { id: "runtime:developer-terminal", family: "shell" },
    action: {
      ...projected,
      goal: `Agent proposed shell command: ${command}`
    },
    policy: { profile: "developer_workstation", version: "2026-07-14" }
  });
  const decision = reviewer.review(envelope);
  const lease =
    decision.verdict === "approved"
      ? createApprovalLease({
          envelope,
          reviewer: decision.reviewer,
          decision: "approved",
          reason: decision.reason,
          ttl_seconds: 60
        })
      : null;

  console.log(
    JSON.stringify(
      {
        command,
        kind: projected.kind,
        effects: projected.effects,
        verdict: decision.verdict,
        action_hash: envelope.action_hash,
        executable: lease ? verifyApprovalLease({ lease, envelope }).valid : false
      },
      null,
      2
    )
  );
}
