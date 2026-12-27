// Decide whether to run a payment by checking the approval that came with it.
// No dependencies, no network calls and no OSuite code.
import { createHash, createPublicKey, verify } from "node:crypto";

const TYPE = "application/vnd.in-toto+json";
const PREDICATE = "https://osuite.ai/attestations/native-tool/v1";
// Written by the SDK next to the fields that the reviewer read.
const SDK_FIELDS = ["osuite_native_call", "runtime_family", "adapter_mode"];

// Anyone can sign for these Ed25519 keys without a private key, and some Node versions accept such signatures.
const LOW_ORDER = new Set([
  "0000000000000000000000000000000000000000000000000000000000000000",
  "0100000000000000000000000000000000000000000000000000000000000000",
  "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05",
  "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a",
  "ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",
  "edffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",
  "eeffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",
]);

const canonical = value => Array.isArray(value) ? `[${value.map(canonical).join(",")}]`
  : value && typeof value === "object" ? `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}:${canonical(value[key])}`).join(",")}}`
  : JSON.stringify(value);

const digest = (toolName, input) => createHash("sha256").update(canonical({ tool_name: toolName, tool_input: input })).digest("hex");

function open(envelope, key) {
  const data = Buffer.from(envelope.payload, "base64"), [signature] = envelope.signatures;
  const signed = Buffer.concat([Buffer.from(`DSSEv1 ${TYPE.length} ${TYPE} ${data.length} `), data]);
  if (envelope.payloadType !== TYPE || data.toString("base64") !== envelope.payload || envelope.signatures.length !== 1
      || !verify(null, signed, key, Buffer.from(signature.sig, "base64"))) throw new Error("signature");
  return JSON.parse(data);
}

/**
 * studioKey      Studio's public key. Get it yourself. Never take it from the payment.
 * workspaceId    The workspace that belongs to this customer.
 * toolName       The tool name the customer uses for payments.
 * approvers      IDs of the people who may approve for this customer.
 * needed         payment => how many of them have to approve it.
 * maxAgeMs       How old the last approval may be.
 */
export function approvalCheck({ studioKey, workspaceId, toolName, approvers, needed = () => 1, maxAgeMs = 15 * 60_000 }) {
  const key = createPublicKey(studioKey), allowed = new Set(approvers);
  const point = key.export({ type: "spki", format: "der" }).subarray(-32);
  point[31] &= 0x7f; // The top bit is the sign of x.
  if (key.asymmetricKeyType !== "ed25519" || LOW_ORDER.has(point.toString("hex"))) throw new Error("studioKey must be a valid Ed25519 public key");
  return function check(payment, envelope, now = Date.now()) {
    const refuse = reason => ({ release: false, reason });
    if (!envelope) return refuse("NO_APPROVAL");
    let statement;
    try { statement = open(envelope, key); } catch { return refuse("BAD_SIGNATURE"); }
    const action = statement.predicate;
    if (statement.predicateType !== PREDICATE) return refuse("WRONG_KIND_OF_RECORD");
    if (action.org_id !== workspaceId) return refuse("OTHER_CUSTOMER");

    // "running" means that every approval the rules ask for is there and the payment
    // is not finished. One approval of two is also signed, with "pending_approval".
    if (action.execution.status !== "running") return refuse("NOT_FULLY_APPROVED");
    const votes = action.approval_receipts;
    if (votes.some(vote => vote.decision !== "allow" || vote.action_id !== action.action_id)) return refuse("NOT_FULLY_APPROVED");
    const people = new Set(votes.map(vote => vote.actor_id).filter(id => allowed.has(id)));
    if (people.size < needed(payment)) return refuse("NOT_ENOUGH_APPROVERS");

    const expected = digest(toolName, payment);
    if (action.input_digest !== expected || votes.some(vote => vote.tool_input_digest !== expected)) return refuse("OTHER_PAYMENT");
    // The sender writes what the reviewer reads, so it has to be the same payment too.
    const shown = Object.fromEntries(Object.entries(action.input_summary).filter(([name]) => !SDK_FIELDS.includes(name)));
    if (canonical(shown) !== canonical(payment)) return refuse("REVIEWER_SAW_SOMETHING_ELSE");

    const last = Math.max(...votes.map(vote => Date.parse(vote.decided_at)));
    if (!(now - last <= maxAgeMs && last - now <= 60_000)) return refuse("TOO_OLD");
    // Store approvalId with a unique constraint in the transaction that books the payment.
    return { release: true, approvalId: action.action_id, approvers: [...people] };
  };
}
