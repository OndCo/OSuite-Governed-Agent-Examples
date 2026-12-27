#!/usr/bin/env python3
"""Checks the signed records in a run folder. Written from FORMAT.md alone, without the source of verify.mjs.

Usage: python3 verify.py run
Needs Python 3.9 or later and the "cryptography" package. It makes no network calls.
"""
import base64, binascii, datetime, hashlib, json, math, os, re, sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa

T_WITNESS = "application/vnd.osuite.witnessed-native-checkpoint.v1+json"
T_CHECKPOINT = "application/vnd.osuite.native-checkpoint.v2+json"
T_PROOF = "application/vnd.in-toto+json"
T_RUNTIME = "application/vnd.osuite.native-runtime-call+json"
OWNER_SCHEMA = "osuite.native_owner_receipt.v2"
OBS_FIELDS = {"status", "timestamp_start", "timestamp_end", "error_message",
              "route_decision", "approval_decision"}
Q_FIELDS = {"schema_version", "org_id", "action_id", "resource_id", "key_id", "input_digest",
            "receipt_id", "complete", "final", "observed_at", "outcome", "resource_reference",
            "previous_proof_digest", "observation_digest"}
SAFE_ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,199}")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z")

failures = []


class Bad(Exception):
    pass


def fail(where, what):
    failures.append(f"{where}: {what}")


def check(cond, where, what):
    if not cond:
        fail(where, what)
    return bool(cond)


def need(cond, what):
    if not cond:
        raise Bad(what)


# ---------------------------------------------------------------- bytes and hashes
def _pairs(pairs):
    d = {}
    for k, v in pairs:
        need(k not in d, f"duplicate JSON key {k!r}")
        d[k] = v
    return d


def _constant(name):
    raise Bad(f"non-JSON number {name}")


def parse(data):
    if isinstance(data, bytes):
        need(not data.startswith(b"\xef\xbb\xbf"), "BOM")
        data = data.decode("utf-8")
    return json.loads(data, object_pairs_hook=_pairs, parse_constant=_constant)


def num(x):
    x = float(x)
    need(math.isfinite(x), "non-finite number")
    if x == 0:
        return "0"
    sign, a = ("-", -x) if x < 0 else ("", x)
    r = repr(a)
    mant, _, exp = r.partition("e")
    exp = int(exp or 0)
    ip, _, fp = mant.partition(".")
    digits = ip + fp
    point = len(ip) + exp
    stripped = digits.lstrip("0")
    point -= len(digits) - len(stripped)
    digits = stripped.rstrip("0")
    k = len(digits)
    if 1e-6 <= a < 1e21:
        if point >= k:
            return sign + digits + "0" * (point - k)
        if point > 0:
            return sign + digits[:point] + "." + digits[point:]
        return sign + "0." + "0" * -point + digits
    e = point - 1
    m = digits[0] + ("." + digits[1:] if k > 1 else "")
    return f"{sign}{m}e{'+' if e >= 0 else '-'}{abs(e)}"


def string(s):
    out = ['"']
    short = {8: "\\b", 9: "\\t", 10: "\\n", 12: "\\f", 13: "\\r", 34: '\\"', 92: "\\\\"}
    for ch in s:
        o = ord(ch)
        if o in short:
            out.append(short[o])
        elif o < 32 or 0xD800 <= o <= 0xDFFF:
            out.append(f"\\u{o:04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def u16(s):
    return s.encode("utf-16-be", "surrogatepass")


def ctext(x):
    if x is None:
        return "null"
    if x is True:
        return "true"
    if x is False:
        return "false"
    if isinstance(x, str):
        return string(x)
    if isinstance(x, (int, float)):
        return num(x)
    if isinstance(x, list):
        return "[" + ",".join(ctext(v) for v in x) + "]"
    need(isinstance(x, dict), f"unencodable {type(x)}")
    return "{" + ",".join(string(k) + ":" + ctext(x[k]) for k in sorted(x, key=u16)) + "}"


def C(x):
    return ctext(x).encode("utf-8")


def H(b):
    return hashlib.sha256(b).hexdigest()


def J(x):
    return H(C(x))


def D(x):
    return "sha256:" + J(x)


def same(a, b):
    return C(a) == C(b)


def without(d, *keys):
    return {k: v for k, v in d.items() if k not in keys}


def instant(s):
    need(isinstance(s, str) and TIME.fullmatch(s), f"not a UTC millisecond time: {s!r}")
    return datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=datetime.timezone.utc)


# ---------------------------------------------------------------- keys and envelopes
def b64(s):
    need(isinstance(s, str), "base64 value is not a string")
    try:
        raw = base64.b64decode(s, validate=True)
    except (binascii.Error, ValueError) as e:
        raise Bad(f"bad base64: {e}")
    need(base64.b64encode(raw).decode() == s, "non-canonical base64")
    return raw


# Anyone can sign for these Ed25519 keys without a private key.
LOW_ORDER = {bytes.fromhex(y) for y in (
    "0000000000000000000000000000000000000000000000000000000000000000",
    "0100000000000000000000000000000000000000000000000000000000000000",
    "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05",
    "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a",
    "ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",
    "edffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",
    "eeffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",
)}


def spki(text):
    """SPKI DER from PEM or base64 DER. Returns (der, key)."""
    need(isinstance(text, str), "key is not a string")
    if "BEGIN" in text:
        m = re.fullmatch(r"\s*-----BEGIN PUBLIC KEY-----(.*?)-----END PUBLIC KEY-----\s*", text, re.S)
        need(m, "not a PUBLIC KEY PEM")
        der = b64("".join(m.group(1).split()))
    else:
        der = b64(text)
    key = serialization.load_der_public_key(der)
    again = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    need(again == der, "key is not canonical SPKI DER")
    # The top bit is the sign of x.
    need(der[-32:-1] + bytes([der[-1] & 0x7F]) not in LOW_ORDER, "key is a low-order point")
    return der, key


def verify_sig(key, sig, msg, ed_only):
    try:
        if isinstance(key, ed25519.Ed25519PublicKey):
            key.verify(sig, msg)
        elif isinstance(key, rsa.RSAPublicKey) and not ed_only:
            key.verify(sig, msg, padding.PKCS1v15(), hashes.SHA256())
        else:
            raise Bad("key algorithm not allowed for this signer")
    except InvalidSignature:
        raise Bad("signature does not verify")


def open_envelope(env, typ, pinned, ed_only=True):
    """pinned = (der, key). Returns (parsed payload, payload bytes)."""
    need(isinstance(env, dict) and set(env) == {"payloadType", "payload", "signatures"}, "envelope members")
    sigs = env["signatures"]
    need(isinstance(sigs, list) and len(sigs) == 1, "need exactly one signature")
    need(isinstance(sigs[0], dict) and set(sigs[0]) == {"keyid", "sig"}, "signature members")
    need(env["payloadType"] == typ, f"payloadType {env['payloadType']!r}")
    P, sig = b64(env["payload"]), b64(sigs[0]["sig"])
    der, key = pinned
    need(sigs[0]["keyid"] == H(der), "keyid does not match the pinned key")
    t = typ.encode()
    msg = b"DSSEv1 %d %s %d " % (len(t), t, len(P)) + P
    verify_sig(key, sig, msg, ed_only)
    obj = parse(P)
    need(isinstance(obj, dict), "payload is not an object")
    need(C(obj) == P, "payload is not canonical JSON")
    return obj, P


# ---------------------------------------------------------------- per record
def manifest(B):
    K = B.get("action_certificate")
    S = B.get("policy_snapshot")
    route = B.get("route_decision")
    if route is None:
        route = (K or {}).get("route_decision")
    if route is None:
        route = (S or {}).get("effective_decision")
    M = {"actionEnvelope": B.get("action_envelope"), "riskResult": B.get("risk_result"),
         "policySnapshot": S, "actionCertificate": K, "routeDecision": route}
    for n in ("approvals", "approval_receipts", "runtime_receipts", "external_verifier_refs"):
        v = B.get(n)
        M[n] = v if isinstance(v, list) else []
    for n in ("attestation", "execution", "outcome"):
        M[n] = B.get(n)
    return M


def check_bundle(w, p, subject, scope, index, seen):
    B = p["proof_bundle"]
    A, K, S = B["action_envelope"], B["action_certificate"], B["policy_snapshot"]
    check(p["org_id"] == scope["org_id"] and p["log_id"] == scope["log_id"], w, "org/log differ from scope")
    check(same(p["position"], scope["first_position"] + index), w, f"position {p['position']} out of sequence")
    check(SAFE_ID.fullmatch(p["agent_id"]) and ".." not in p["agent_id"], w, "unsafe agent_id")
    aid = p["action_id"]
    check(re.fullmatch(r"act_[0-9a-f]{64}", aid), w, "action_id form")
    check(aid not in seen, w, "duplicate action_id")
    seen.add(aid)
    instant(p["created_at"])
    for obj, v in ((B, "proof_bundle"), (A, "action_envelope"), (K, "action_certificate"), (S, "policy_snapshot")):
        check(obj.get("schema_version") == f"osuite.{v}.v1", w, f"{v} schema_version")
    check(not B.get("derived_from_legacy"), w, "legacy backfill")
    check(A.get("org_id") == p["org_id"] and A.get("agent_id") == p["agent_id"] and A.get("action_id") == aid,
          w, "envelope ids differ from predicate")
    check(A.get("runtime_family") == "sdk_tool_runtime" and A.get("adapter_mode") == "sdk_wrapper", w, "runtime family/adapter")
    check(A.get("runtime_session_id") == "sess_" + aid[4:], w, "runtime_session_id")
    check(A.get("tool_use_id") == "tool_" + aid[4:], w, "tool_use_id")

    M = manifest(B)
    dm = D(M)
    for label, got in (("manifest.digest", B.get("manifest", {}).get("digest")),
                       ("integrity.manifest_digest", B.get("integrity", {}).get("manifest_digest")),
                       ("integrity.bundle_digest", B.get("integrity", {}).get("bundle_digest"))):
        check(got == dm, w, f"{label}: computed {dm}, recorded {got}")
    check(same(subject, [{"name": aid, "digest": {"sha256": J(M)}}]), w, "statement subject does not match manifest")

    refs = K["integrity_references"]
    members = ("action_envelope", "risk_result", "uncertainty_result", "policy_snapshot", "evidence_summary")
    names = ("action_digest", "risk_digest", "uncertainty_digest", "policy_digest", "evidence_digest")
    for mem, name in zip(members, names):
        v = K.get(mem)
        d = D({} if v is None else v)
        check(refs.get(name) == d, w, f"certificate {name}: computed {d}, recorded {refs.get(name)}")
    cert = {mem: K.get(mem) for mem in members}
    cert["route_decision"] = K.get("route_decision")
    cd = D(cert)
    for label, got in (("K", refs.get("certificate_digest")), ("B", B.get("integrity", {}).get("certificate_digest"))):
        check(got == cd, w, f"certificate_digest ({label}): computed {cd}, recorded {got}")
    check(same(K.get("policy_snapshot"), S), w, "certificate policy differs from bundle")
    check(same(K.get("risk_result"), B.get("risk_result")), w, "certificate risk differs from bundle")
    check(same(K.get("route_decision"), B.get("route_decision")), w, "certificate route differs from bundle")
    check(S.get("effective_decision") == M["routeDecision"], w, "effective_decision differs from route")
    KA = K["action_envelope"]
    for f in ("org_id", "agent_id", "action_id", "runtime_session_id", "tool_use_id", "action_type",
              "declared_goal", "target_systems", "input_summary", "native_resource",
              "native_runtime_signing", "cava"):
        check(same(KA.get(f), A.get(f)), w, f"certificate envelope {f} differs from registration")
    return B, A, K, S, M


def check_call(w, rec, p, A, trust):
    summary = parse(A["input_summary"])
    m = summary["osuite_native_call"]
    check(m.get("schema_version") == "osuite.native_tool_call.v1", w, "native call schema_version")
    args = without(summary, "osuite_native_call", "runtime_family", "adapter_mode")
    name = A["action_type"]
    nr = A["native_resource"]
    description = {"action_type": name, "declared_goal": name, "systems_touched": A["target_systems"],
                   "reversible": True, "input_summary": args}
    binding = {"name": name, "revision": "fleet-v1", "description": description,
               "nativeResource": without(nr, "input_digest")}
    for field, value in (("input_digest", J({"tool_name": name, "tool_input": args})),
                         ("operation_digest", H(args["ticket"].encode("utf-8"))),
                         ("binding_digest", J(binding))):
        check(m.get(field) == value, w, f"{field}: computed {value}, recorded {m.get(field)}")
    check(nr.get("input_digest") == m.get("input_digest"), w, "native_resource.input_digest differs from call")
    if A.get("tool_input_digest") is not None:
        check(A["tool_input_digest"] == m.get("input_digest"), w, "tool_input_digest differs from call")

    rs = A["native_runtime_signing"]
    check(rs.get("status") == rec.get("runtime_signing"), w, "runtime signing status differs")
    try:
        keyid = rs["dsse_envelope"]["signatures"][0]["keyid"]
        pins = []
        for e in trust["runtimes"]:
            if e.get("agent_id") != p["agent_id"] or ("org_id" in e and e["org_id"] != p["org_id"]):
                continue
            pin = spki(e["public_key"])
            if H(pin[0]) == keyid:
                pins.append(pin)
        need(len(pins) == 1, f"{len(pins)} pinned executor keys match")
        x, _ = open_envelope(rs["dsse_envelope"], T_RUNTIME, pins[0], ed_only=False)
        want = {"schema_version": "osuite.native_runtime_call.v1", "org_id": p["org_id"],
                "agent_id": p["agent_id"], "action_id": p["action_id"], "input_digest": m.get("input_digest"),
                "operation_digest": m.get("operation_digest"), "binding_digest": m.get("binding_digest")}
        check(same(x, want), w, "executor statement does not match the call")
    except Exception as e:
        fail(w, f"executor signature: {e}")
    return m, args


def check_policy(w, p, A, S, route, policies):
    rows = [r for r in policies["records"] if r.get("revision") == S.get("context_revision")]
    if not check(len(rows) == 1, w, f"{len(rows)} policy rows for revision {S.get('context_revision')}"):
        return
    record = rows[0]["record"]
    check(J(record) == rows[0]["revision"], w, "policy context record does not hash to its revision")
    check(record.get("schema") == "osuite.policy-context-record.v1", w, "policy record schema")
    check(record.get("policy_context_fingerprint") == S.get("policy_context_fingerprint"), w, "policy fingerprint differs")

    def item(kind, ident, revision):
        found = [c for c in policies["content"]
                 if c.get("kind") == kind and c.get("id") == ident and c.get("revision") == revision]
        if not check(revision is not None and len(found) == 1, w, f"policy history incomplete: {kind} {ident} {revision}"):
            return None
        c = found[0]
        if c.get("content_redacted"):
            fail(w, f"{kind} {ident} is redacted: reference-only, cannot be hashed")
            return None
        check(J(c["content"]) == c["revision"], w, f"{kind} content does not hash to revision {revision}")
        return c["content"]

    applying = []
    for ref in record["policies"]:
        content = item("policy", ref["id"], ref["revision"])
        if content is None:
            continue
        check(content.get("id") == ref["id"] and content.get("policy_type") == ref["policy_type"], w, "policy id/type differ")
        if content.get("policy_type") != "require_approval":
            fail(w, f"policy type {content.get('policy_type')!r} cannot be evaluated")
            continue
        agents = content.get("agent_ids")
        types = content["rules"].get("action_types") or []
        if (agents is None or p["agent_id"] in agents) and A["action_type"] in types:
            applying.append(ref["id"])
    for ref in record.get("risk_templates") or []:
        item("risk_template", ref.get("id"), ref.get("revision"))
    if record.get("builtin_controls") is not None:
        item("builtin_controls", None, record["builtin_controls"].get("revision"))
    if record.get("rule_rollout") is not None:
        item("rule_rollout", None, record["rule_rollout"].get("revision"))

    meta = S.get("effective_rule_metadata") or []
    for e in meta:
        if e.get("source") == "policy":
            check(any(r["id"] == e.get("rule_id") and r["revision"] == e.get("policy_revision")
                      and r["policy_type"] == e.get("rule_type") for r in record["policies"]),
                  w, "rule metadata does not match the policy record")
    ids = [e.get("rule_id") for e in meta]
    check(sorted(ids) == sorted(S.get("matched_rules") or []), w, "metadata ids differ from matched_rules")
    check(S.get("effective_rule_count") == len(meta), w, "effective_rule_count")
    check(all(e.get("outcome_action") == route for e in meta), w, "rule outcome_action differs from route")
    check(sorted(applying) == sorted(S.get("matched_rules") or []), w,
          f"rule in force applies {applying} but matched_rules is {S.get('matched_rules')}")
    want = "require_approval" if applying else "allow"
    check(route == want, w, f"rule in force gives {want}, recorded route {route}")


def receipt_hash_ok(w, r, label):
    h = J(without(r, "receipt_hash"))
    check(r.get("receipt_hash") == h, w, f"{label} receipt_hash: computed {h}, recorded {r.get('receipt_hash')}")


def fingerprint(A, S, B, m):
    Y = without(S, "context_revision", "policy_context_fingerprint")
    for n in ("matched_rules", "effective_rule_metadata", "decision_reason_codes", "required_actors", "required_checks"):
        if isinstance(Y.get(n), list):
            Y[n] = sorted(Y[n], key=lambda v: u16(ctext(v)))
    X = {"execution_boundary": {"terminal_action_available": False},
         "policy_context_fingerprint": S.get("policy_context_fingerprint"),
         "policy_snapshot": Y, "route_decision": B.get("route_decision")}
    seed = [("v", 2), ("agent_id", A.get("agent_id")), ("runtime_session_id", A.get("runtime_session_id")),
            ("action_type", A.get("action_type")), ("declared_goal", A.get("declared_goal")),
            ("authorization_scope", None), ("systems_touched", sorted(A["target_systems"], key=u16)),
            ("cava_fingerprint", A["cava"]["fingerprint"]), ("tool_input_digest", m["input_digest"]),
            ("authorization_context", X)]
    text = "{" + ",".join(string(k) + ":" + ctext(v) for k, v in seed) + "}"
    return "apfp_" + H(text.encode("utf-8"))


def check_decision(w, p, B, A, K, S, M, m):
    route = M["routeDecision"]
    obs = p["observation"]
    cava = A["cava"]
    admission = (B.get("runtime_receipts") or [{}])[0].get("decision")
    state = (B.get("approval_summary") or {}).get("approval_state")

    fp = J(without(cava["canonical_action"], "raw_operation"))
    check(cava.get("fingerprint") == fp, w, f"cava fingerprint: computed {fp}, recorded {cava.get('fingerprint')}")
    sk = J({k: cava["ir"][k] for k in ("actor", "operation", "resource", "effect", "authority_boundary",
                                       "data_boundary", "approval_binding")})
    check(cava["ir"].get("semantic_key") == sk, w, "cava ir semantic_key")
    check(cava["verification"].get("semantic_key") == sk, w, "cava verification semantic_key")
    receipt_hash_ok(w, cava["receipt"], "cava")
    check(B["risk_result"]["governance_signals"].get("semantic_key") == m["input_digest"], w, "risk semantic_key")

    receipts = B.get("approval_receipts") or []
    check(same(receipts, (A.get("approval_context") or {}).get("receipts") or []), w,
          "approval receipts differ from the envelope's approval_context")
    if route == "allow":
        check(admission == "admitted", w, f"admission {admission!r} for automatic release")
        check(B.get("approvals") == [] and receipts == [], w, "automatic release carries a vote")
        check(obs.get("approval_decision") is None, w, "automatic release has an approval_decision")
        check(state == "not_required", w, f"approval_state {state!r}")
        return "allowed automatically", False
    check(route == "require_approval", w, f"unknown route {route!r}")
    check(admission == "review", w, f"admission {admission!r} for referral")
    if not check(len(receipts) == 1, w, f"{len(receipts)} approval receipts, expected one"):
        return "no vote", False
    R = receipts[0]
    receipt_hash_ok(w, R, "approval")
    fields = ["actor_id", "actor_type", "source", "decision", "decided_at"]
    if "reviewer_role" in R:  # Studio records it from December 2026
        fields.append("reviewer_role")
    check(same(B.get("approvals"), [{f: R.get(f) for f in fields}]), w, "approvals list differs from the signed receipt (reviewer/decision)")
    check(R.get("actor_type") == "human_approver" and R.get("source") == "workspace", w, "reviewer type/source")
    aid = A["action_id"]
    check(R.get("action_id") == aid, w, "receipt action_id")
    check(R.get("workflow_id") == "wf_" + aid, w, "receipt workflow_id")
    check(R.get("policy_id") == S.get("policy_version_id"), w, "receipt policy_id")
    check(R.get("tool_input_digest") == m["input_digest"], w, "receipt tool_input_digest")
    check(R.get("approval_binding") == "canonical_fingerprint", w, "receipt approval_binding")
    check(R.get("canonical_fingerprint") == cava.get("fingerprint"), w, "receipt canonical_fingerprint")
    sc = R.get("approval_scope") or {}
    check(sc.get("action_id") == aid and sc.get("canonical_fingerprint") == cava.get("fingerprint")
          and sc.get("kind") == "single_action" and sc.get("reusable") is False, w, "approval scope")
    af = fingerprint(A, S, B, m)
    check(R.get("approval_fingerprint") == af, w, f"approval_fingerprint: computed {af}, recorded {R.get('approval_fingerprint')}")
    d = R.get("decision")
    check(d in ("allow", "deny") and d == obs.get("approval_decision"), w, "receipt decision differs from observation")
    check(R.get("workflow_state") == {"allow": "approved", "deny": "denied"}.get(d), w, "workflow_state")
    check(state == {"allow": "satisfied", "deny": "denied"}.get(d), w, f"approval_state {state!r}")
    who = R.get("actor_id")
    if d != "deny":
        return f"approved by {who}", False

    check(B.get("proof_kind") == "non_execution_proof", w, "denial without non_execution_proof")
    ne = B["outcome"].get("non_execution") or {}
    check(ne.get("source") == "approver", w, "non_execution source")
    for f in ("decision", "actor_id", "action_id", "reason", "decided_at"):
        check(f in ne and ne.get(f) == R.get(f), w, f"non_execution {f} differs from receipt")
    check(ne.get("input_digest") == m["input_digest"] and ne.get("input_digest_kind") == "tool_input", w, "non_execution input digest")
    check(ne.get("rule_ids") == [] and "guard_decision_id" in ne and ne["guard_decision_id"] is None, w, "non_execution rule/guard ids")
    for label, o in (("observation", obs), ("execution", B["execution"]), ("outcome", B["outcome"])):
        check(o.get("status") == "failed" and o.get("timestamp_end") == R.get("decided_at"), w, f"denied {label} status/end")
    prior = dict(M)
    prior["approvals"], prior["approval_receipts"] = [], []
    prior["actionEnvelope"] = dict(K["action_envelope"], tool_input_digest=m["input_digest"])
    prior["execution"] = {"status": "pending_approval", "decision": "require_approval"}
    prior["outcome"] = {"status": "pending_approval"}
    pd = D(prior)
    check(ne.get("previous_proof_digest") == pd, w,
          f"denial previous_proof_digest: computed {pd}, recorded {ne.get('previous_proof_digest')}")
    return f"denied by {who}", True


def check_target(w, p, B, A, M, trust):
    Q_wrap = B["outcome"].get("native_owner_receipt")
    Lc = B["outcome"].get("native_owner_closure")
    if not check(isinstance(Q_wrap, dict) and isinstance(Lc, dict), w, "target receipt or closure missing"):
        return "unknown"
    before = len(failures)
    check(set(Q_wrap) == {"claims", "signature"}, w, "owner receipt members")
    Q = Q_wrap["claims"]
    nr = A["native_resource"]
    check(set(Q) == Q_FIELDS, w, f"owner claim fields differ: {sorted(set(Q) ^ Q_FIELDS)}")
    check(Q.get("schema_version") == OWNER_SCHEMA and nr.get("receipt_schema") == OWNER_SCHEMA, w, "owner schema")
    check(Q.get("org_id") == p["org_id"] and Q.get("action_id") == p["action_id"], w, "owner org/action")
    for f in ("resource_id", "key_id", "input_digest"):
        check(Q.get(f) == nr.get(f), w, f"owner {f} differs from native_resource")
    for f in ("resource_id", "receipt_id"):
        v = Q.get(f)
        check(isinstance(v, str) and SAFE_ID.fullmatch(v) and ".." not in v, w, f"unsafe {f}")
    check(Q.get("complete") is True and Q.get("final") is True, w, "owner receipt not complete and final")

    pins = []
    for e in trust["owners"]:
        der, key = spki(e["public_key"])
        if e.get("resource_id") == Q.get("resource_id") and H(der) == Q.get("key_id"):
            pins.append((e, der, key))
    if check(len(pins) == 1, w, f"{len(pins)} pinned owner keys match"):
        e, der, key = pins[0]
        classes = [p.get("evidence_class")] + [o.get("evidence_class") for o in trust["owners"]
                                               if H(spki(o["public_key"])[0]) == Q.get("key_id")]
        check(all(c in (None, "resource_signed") for c in classes), w, "evidence_class is not resource_signed")
        try:
            need(len(der) == 44 and "BEGIN" not in e["public_key"], "owner key is not base64 44-byte Ed25519 DER")
            verify_sig(key, b64(Q_wrap["signature"]), Q["schema_version"].encode() + b"\n" + C(Q), True)
        except Exception as ex:
            fail(w, f"target signature: {ex}")
        at = instant(Q.get("observed_at"))
        if e.get("valid_from") is not None:
            check(instant(e["valid_from"]) <= at, w, "owner key not yet valid")
        if e.get("valid_until") is not None:
            check(at < instant(e["valid_until"]), w, "owner key expired")

    obs = p["observation"]
    want = {"schema_version": "osuite.native_owner_closure.v1", "source": "resource_owner",
            "closed_by": {"resource_id": Q.get("resource_id")},
            "authentication": {"method": "ed25519", "key_id": Q.get("key_id")},
            "previous_proof_digest": Q.get("previous_proof_digest"), "original": obs}
    check(same(Lc, want), w, "owner closure differs from required form / observation")
    od = J(Lc.get("original"))
    check(Q.get("observation_digest") == od, w, f"observation_digest: computed {od}, recorded {Q.get('observation_digest')}")
    check(set(obs) == OBS_FIELDS, w, "observation fields")
    start = instant(obs.get("timestamp_start"))
    if obs.get("timestamp_end") is not None:
        instant(obs["timestamp_end"])
    check(obs.get("status") in ("running", "completed", "failed"), w, "observation status")
    check(obs.get("approval_decision") in ("allow", None), w, "observation approval_decision")
    check(obs.get("route_decision") == M["routeDecision"], w, "observation route differs from bundle")
    for label, o in (("execution", B.get("execution") or {}), ("outcome", B.get("outcome") or {})):
        check(o.get("status") == obs.get("status") and o.get("timestamp_end") == obs.get("timestamp_end"),
              w, f"{label} status/end differ from observation")
    now = datetime.datetime.now(datetime.timezone.utc)
    check(start <= instant(Q.get("observed_at")) <= now + datetime.timedelta(seconds=30), w, "observed_at out of range")

    prior = dict(M)
    prior["outcome"] = without(M["outcome"], "native_owner_receipt", "native_owner_closure")
    pd = D(prior)
    if pd != Q.get("previous_proof_digest"):
        rc = prior["outcome"].get("resource_confirmation")
        if isinstance(rc, dict) and rc.get("source") == "workspace_reviewer":
            prior["outcome"] = without(prior["outcome"], "resource_confirmation")
            pd = D(prior)
    check(Q.get("previous_proof_digest") == pd, w,
          f"target previous_proof_digest: computed {pd}, recorded {Q.get('previous_proof_digest')}")

    out, ref = Q.get("outcome"), Q.get("resource_reference")
    if out == "committed":
        check(isinstance(ref, str) and re.fullmatch(r"[A-Za-z0-9_:/.-]{1,240}", ref), w, "committed without a valid reference")
    elif out == "absent":
        check(ref is None and "resource_reference" in Q, w, "absent with a reference")
    else:
        fail(w, f"unknown target outcome {out!r}")
    return out if len(failures) == before else "unknown"


# ---------------------------------------------------------------- main
def load(run, name):
    with open(os.path.join(run, name), "rb") as f:
        return parse(f.read())


def run_checks(run):
    scope = load(run, "scope.json")
    package = load(run, "records.json")
    policies = load(run, "policies.json")
    trust = load(run, "trust/keys.json")
    with open(os.path.join(run, "trust/witness.pub.pem"), "rb") as f:
        witness = spki(f.read().decode("ascii"))
    proof_key, cp_key = spki(trust["proof"]), spki(trust["checkpoint"])
    check(len({witness[0], proof_key[0], cp_key[0]}) == 3, "trust", "proof/checkpoint/witness keys not distinct")
    for o in trust["owners"]:
        check(spki(o["public_key"])[0] not in (witness[0], proof_key[0], cp_key[0]), "trust", "owner reuses a Studio/witness key")

    check(set(scope) == {"org_id", "log_id", "first_position", "last_position"}, "scope", "scope members")
    F, L = scope["first_position"], scope["last_position"]
    check(all(type(v) is int and 0 < v <= 2**53 - 1 for v in (F, L)), "scope", "positions")
    check(SAFE_ID.fullmatch(scope["org_id"]) and ".." not in scope["org_id"], "scope", "unsafe org_id")
    check(UUID.fullmatch(scope["log_id"]), "scope", "log_id is not a lowercase UUID")

    check(set(package) == {"schema_version", "records"} and package["schema_version"] == "osuite.native_proof_package.v2",
          "package", "package members/schema")
    records = package["records"]

    cp = None
    try:
        inner, _ = open_envelope(load(run, "checkpoint.json"), T_WITNESS, witness)
    except Exception as e:
        fail("checkpoint", f"witness signature: {e}")
        inner = None
    if inner is not None:
        try:
            cp, _ = open_envelope(inner, T_CHECKPOINT, cp_key)
        except Exception as e:
            fail("checkpoint", f"Studio checkpoint signature: {e}")
    if cp is not None:
        check(set(cp) == {"schema_version", "scope", "count", "head"}, "checkpoint", "members")
        check(cp.get("schema_version") == "osuite.native_checkpoint.v2", "checkpoint", "schema_version")
        check(same(cp.get("scope"), scope), "checkpoint", "scope differs from the pinned scope")
        count = cp.get("count")
        check(type(count) is int and 1 <= count == L - F + 1 <= 1000, "checkpoint", "count does not match scope")
        check(count == len(records), "checkpoint", f"count {count} but {len(records)} records")
        h = J(["osuite.native_checkpoint.v2", scope])
        for r in records:
            h = J([h, J(r)])
        check(h == cp.get("head"), "checkpoint", f"hash chain head: computed {h}, recorded {cp.get('head')}")

    seen = set()
    for i, rec in enumerate(records):
        w = f"position {F + i}"
        tool, args, decision, target = "?", None, "unverified", "unknown"
        try:
            check(set(rec) == {"schema_version", "proof_signing", "runtime_signing", "payload_sha256", "dsse_envelope"}, w, "record members")
            check(rec.get("schema_version") == "osuite.native_proof.v2", w, "record schema_version")
            check(rec.get("proof_signing") == "signed" and rec.get("runtime_signing") == "signed", w, "signing states are not 'signed'")
            try:
                st, P = open_envelope(rec["dsse_envelope"], T_PROOF, proof_key)
            except Exception as e:
                fail(w, f"Studio proof signature: {e}")
                st = parse(b64(rec["dsse_envelope"]["payload"]))
                P = b64(rec["dsse_envelope"]["payload"])
            check(H(P) == rec.get("payload_sha256"), w, "payload_sha256")
            check(st.get("_type") == "https://in-toto.io/Statement/v1", w, "statement _type")
            check(st.get("predicateType") == "https://osuite.ai/attestations/native-tool/v2", w, "predicateType")
            p = st["predicate"]
            B, A, K, S, M = check_bundle(w, p, st.get("subject"), scope, i, seen)
            tool = A.get("action_type")
            m, args = check_call(w, rec, p, A, trust)
            check_policy(w, p, A, S, M["routeDecision"], policies)
            decision, denied = check_decision(w, p, B, A, K, S, M, m)
            if denied:
                o = B["outcome"]
                check("native_owner_receipt" not in o and "native_owner_closure" not in o, w, "denied call has target evidence")
                target = "not dispatched (workspace denial; see the target's own log)"
            else:
                target = check_target(w, p, B, A, M, trust)
        except Exception as e:
            fail(w, f"cannot be checked: {type(e).__name__}: {e}")
        print(f"{F + i}  {tool}  {json.dumps(args, sort_keys=True)}  decision: {decision}  target: {target}")


def main():
    if len(sys.argv) != 2:
        print("usage: verify.py <run-directory>")
        return 2
    try:
        run_checks(sys.argv[1])
    except Exception as e:
        fail("input", f"cannot be checked: {type(e).__name__}: {e}")
    if failures:
        print(f"FAILED ({len(failures)} checks)")
        for f in failures:
            print(" -", f)
        return 1
    scope = load(sys.argv[1], "scope.json")
    print(f"OK. Positions {scope['first_position']} to {scope['last_position']} are all present. The signatures, the ordered "
          "hashes and the witnessed count match. A change that never entered this log is not covered.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
