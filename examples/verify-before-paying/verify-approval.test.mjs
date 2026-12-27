import assert from "node:assert/strict";
import { createHash, generateKeyPairSync, sign } from "node:crypto";
import { test } from "node:test";
import { approvalCheck } from "./verify-approval.mjs";

const { publicKey, privateKey } = generateKeyPairSync("ed25519"), type = "application/vnd.in-toto+json";
const payment = { account: "31974538", amount: 250000 }, at = Date.parse("2026-12-27T12:00:00Z");
const digest = createHash("sha256").update('{"tool_input":{"account":"31974538","amount":250000},"tool_name":"pay"}').digest("hex");
const vote = { action_id: "act_1", actor_id: "ana", decision: "allow", tool_input_digest: digest, decided_at: "2026-12-27T11:59:00Z" };
const action = { action_id: "act_1", org_id: "org_1", execution: { status: "running" }, input_digest: digest, input_summary: payment, approval_receipts: [vote] };

function seal(statement) {
  const data = Buffer.from(JSON.stringify(statement));
  const sig = sign(null, Buffer.concat([Buffer.from(`DSSEv1 ${type.length} ${type} ${data.length} `), data]), privateKey).toString("base64");
  return { payloadType: type, payload: data.toString("base64"), signatures: [{ sig }] };
}
const statement = (change = {}, predicateType = "https://osuite.ai/attestations/native-tool/v1") => ({ predicateType, predicate: { ...action, ...change } });
const check = approvalCheck({ studioKey: publicKey.export({ type: "spki", format: "pem" }), workspaceId: "org_1", toolName: "pay", approvers: ["ana", "ben"] });
const answer = (value, input = payment) => check(input, value, at).reason ?? "RELEASE";

test("refuses a Studio key that anyone can sign for", () => {
  const der = Buffer.from(`302a300506032b657003210001${"00".repeat(31)}`, "hex").toString("base64");
  assert.throws(() => approvalCheck({ studioKey: `-----BEGIN PUBLIC KEY-----\n${der}\n-----END PUBLIC KEY-----\n`, workspaceId: "org_1", toolName: "pay", approvers: ["ana"] }), /valid Ed25519/);
});

test("releases the payment that was approved", () => assert.equal(answer(seal(statement())), "RELEASE"));

test("refuses another kind of record signed with the same key", () =>
  assert.equal(answer(seal(statement({}, "https://osuite.ai/attestations/custom-target/v1"))), "WRONG_KIND_OF_RECORD"));

test("does not count a refusal or a vote on another action", () => {
  for (const change of [{ decision: "deny" }, { action_id: "act_2" }]) {
    assert.equal(answer(seal(statement({ approval_receipts: [vote, { ...vote, actor_id: "ben", ...change }] }))), "NOT_FULLY_APPROVED");
  }
});

test("refuses envelopes that are not exactly what Studio signed", () => {
  const good = seal(statement());
  for (const bad of [{}, "x", [], 1, { ...good, signatures: null }, { ...good, signatures: [{}] }, { ...good, signatures: [...good.signatures, ...good.signatures] },
    { ...good, payload: null }, { ...good, payload: good.payload + "AAAA" }, { ...good, payload: good.payload.replace(/=*$/, "=AA") }, { ...good, payloadType: "text/plain" }]) {
    assert.equal(answer(bad), "BAD_SIGNATURE");
  }
});
