// Play the bank: run every payment in samples/ through the check.
import { readFileSync } from "node:fs";
import { approvalCheck } from "./verify-approval.mjs";

const read = name => readFileSync(new URL(`./samples/${name}`, import.meta.url), "utf8");
const { customer, cases } = JSON.parse(read("cases.json")), booked = new Set();
let wrong = 0;

for (const { name, received_at, payment, approval, expect, approvers = customer.approvers } of cases) {
  const check = approvalCheck({ studioKey: read("studio-proof.pub.pem"), workspaceId: customer.workspace_id, toolName: customer.tool_name, approvers,
    needed: ({ amount }) => amount > customer.two_approvals_above ? 2 : 1 });
  const answer = check(payment, approval, Date.parse(received_at));
  // In a real system this is a unique constraint in the booking transaction.
  const result = !answer.release ? answer.reason : booked.has(answer.approvalId) ? "ALREADY_USED" : "RELEASE";
  if (result === "RELEASE") booked.add(answer.approvalId);
  if (result !== expect) wrong++;
  console.log(`${result === expect ? "ok   " : "WRONG"} ${name}: ${result}${result === expect ? "" : `, expected ${expect}`}`);
}
console.log(wrong ? `${wrong} of ${cases.length} answers are wrong` : `All ${cases.length} answers are as expected`);
process.exitCode = wrong ? 1 : 0;
