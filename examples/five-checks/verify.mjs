import { createHash, createPublicKey, verify } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join, basename } from 'node:path';

const labels = { export: 'Export', connect: 'Connect', missing: 'Missing', altered: 'Altered', after_exit: 'After Exit' };
const findings = [], records = [];
const object = x => x !== null && typeof x === 'object' && !Array.isArray(x);
const list = x => Array.isArray(x) && x.every(object);
const present = x => x != null && (typeof x !== 'string' || x.trim().length > 0);
const iso = x => typeof x === 'string' && Number.isFinite(Date.parse(x)) && new Date(x).toISOString() === x;
function issue(check, code, text, position = null) {
  findings.push({ check, position, code, text });
}
function need(fields, pos) {
  for (const [name, value] of Object.entries(fields))
    if (!present(value)) issue('export', 'field', 'Missing ' + name, pos);
}

// Sort JSON keys recursively. All digests here use UTF-8 and SHA-256.
function canonical(x) {
  if (Array.isArray(x)) return '[' + x.map(canonical).join(',') + ']';
  if (!object(x)) return JSON.stringify(x);
  return '{' + Object.keys(x).sort().map(k => JSON.stringify(k) + ':' + canonical(x[k])).join(',') + '}';
}
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const digest = x => sha(canonical(x) ?? '');
const prefixed = x => 'sha256:' + digest(x);
const same = (a, b) => canonical(a) === canonical(b);
const inputHash = (tool_name, tool_input) => digest({ tool_name, tool_input });
const decode = s => Buffer.from(s, 'base64');

// Anyone can sign for these Ed25519 keys without a private key, and some Node versions accept such signatures.
const lowOrder = new Set([
  '0000000000000000000000000000000000000000000000000000000000000000',
  '0100000000000000000000000000000000000000000000000000000000000000',
  '26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05',
  'c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a',
  'ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f',
  'edffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f',
  'eeffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f',
]);
function usable(key) {
  const point = key.export({ type: 'spki', format: 'der' }).subarray(-32);
  point[31] &= 0x7f; // The top bit is the sign of x.
  return lowOrder.has(point.toString('hex')) ? null : key;
}

// Read PEM or base64 SPKI. A public key must be obtained independently.
function publicKey(s) {
  try {
    if (s.startsWith('-----BEGIN PUBLIC KEY-----')) return usable(createPublicKey(s));
    if (decode(s).toString('base64') === s) return usable(createPublicKey({ key: decode(s), format: 'der', type: 'spki' }));
  } catch {}
  return null;
}
const fingerprint = key => key && sha(key.export({ type: 'spki', format: 'der' }));
function signed(key, bytes, signature) {
  if (!key || typeof signature !== 'string') return false;
  const raw = decode(signature);
  if (raw.toString('base64') !== signature) return false;
  return verify(key.asymmetricKeyType === 'rsa' ? 'sha256' : null, bytes, key, raw);
}
function pin(key, role, type = 'ed25519') {
  if (key?.asymmetricKeyType === type) return key;
  issue('after_exit', 'key', 'Missing or invalid key for ' + role);
  return null;
}

// Verify the DSSE length prefixes, exact payload, key identifier and signature.
function envelope(e, media, key, role, pos) {
  let value;
  try {
    const bytes = decode(e.payload);
    value = JSON.parse(bytes);
    const prefix = Buffer.from(`DSSEv1 ${Buffer.byteLength(media)} ${media} ${bytes.length} `);
    const sig = e.signatures[0];
    const shape = same(Object.keys(e).sort(), ['payload', 'payloadType', 'signatures']) && e.payloadType === media;
    const signer = list(e.signatures) && e.signatures.length === 1 && sig.keyid === fingerprint(key);
    const exact = bytes.toString('base64') === e.payload && bytes.equals(Buffer.from(canonical(value)));
    if (shape && signer && exact && signed(key, Buffer.concat([prefix, bytes]), sig.sig)) return value;
  } catch {}
  issue('altered', 'signature', 'Invalid ' + role + ' envelope', pos);
  return value ?? {}; // Keep readable fields for diagnostics.
}

// Rebuild the manifest both before and after the owner attached its receipt.
function manifest(b, outcome) {
  const data = { actionEnvelope: b.action_envelope, riskResult: b.risk_result ?? null, policySnapshot: b.policy_snapshot,
    actionCertificate: b.action_certificate, routeDecision: b.route_decision, outcome,
    execution: b.execution ?? null, attestation: b.attestation ?? null };
  for (const k of ['approvals', 'approval_receipts', 'runtime_receipts', 'external_verifier_refs']) data[k] = b[k] ?? [];
  return prefixed(data);
}
function certificate(c) {
  const parts = { route_decision: c.route_decision }, refs = c.integrity_references ?? {};
  const fields = { action: 'action_envelope', risk: 'risk_result', policy: 'policy_snapshot',
    uncertainty: 'uncertainty_result', evidence: 'evidence_summary' };
  for (const [name, k] of Object.entries(fields)) {
    parts[k] = c[k];
    if (prefixed(c[k] ?? {}) !== refs[name + '_digest']) return false;
  }
  return prefixed(parts) === refs.certificate_digest;
}

// Verify both checkpoint signatures and fold the complete rows in log order.
function checkpoint(rows, scope, file, witness, key) {
  const nested = envelope(file, 'application/vnd.osuite.witnessed-native-checkpoint.v1+json', witness, 'custodian');
  const seal = envelope(nested, 'application/vnd.osuite.native-checkpoint.v2+json', key, 'Studio checkpoint');
  const schema = 'osuite.native_checkpoint.v2';
  let head = digest([schema, scope]);
  for (const row of rows) head = digest([head, digest(row)]);
  if (seal.schema_version !== schema || seal.head !== head) issue('altered', 'head', 'Ordered record hashes differ');
  if (!same(seal.scope, scope)) issue('missing', 'scope', 'Range differs from the witnessed scope');
  if (!rows.length || rows.length !== seal.count || rows.length !== scope.last_position - scope.first_position + 1)
    issue('missing', 'count', 'Record count differs from range or signed count');
  return seal.count;
}

// Match every archived context and content object to its digest, including unrelated rules.
function archive(policies) {
  const contexts = new Map(), content = new Map();
  if (policies.missing.length) issue('missing', 'archive', 'Studio reported missing policy material');
  for (const item of policies.content) {
    if (item.content_redacted || digest(item.content) !== item.revision)
      issue('altered', 'rule_hash', 'Cannot reproduce ' + item.kind + ' ' + item.revision);
    if (content.has(item.revision)) issue('altered', 'duplicate', 'Repeated policy content');
    content.set(item.revision, item);
  }
  for (const { revision, record } of policies.records) {
    if (digest(record) !== revision || contexts.has(revision)) issue('altered', 'context_hash', 'Invalid context ' + revision);
    contexts.set(revision, record);
    const groups = { policy: record.policies, risk_template: record.risk_templates,
      builtin_controls: [record.builtin_controls], rule_rollout: record.rule_rollout ? [record.rule_rollout] : [] };
    for (const [kind, refs] of Object.entries(groups)) for (const ref of refs) {
      const item = content.get(ref.revision);
      if (item?.kind !== kind || item?.id !== (ref.id ?? null)) issue('missing', 'content', 'Missing ' + kind + ' ' + ref.revision);
    }
  }
  return { contexts, content };
}

// Find the scoped review rule even when it no longer covers a resize.
function policyFor(x, db) {
  const { p, b, a, pos, problem } = x, policy = b.policy_snapshot ?? {};
  const context = db.contexts.get(policy.context_revision);
  if (!context || context.policy_context_fingerprint !== policy.policy_context_fingerprint)
    problem('connect', 'context', 'Cannot link signed context_revision to archive');
  const choices = (context?.policies ?? []).map(r => db.content.get(r.revision)).filter(item =>
    item?.content?.policy_type === 'require_approval' && same(item.content.agent_ids, [p.agent_id]));
  if (choices.length !== 1) problem('connect', 'rule', 'Expected one review policy for this agent');
  const { id, revision, content } = choices[0] ?? {};
  if (content?.id !== id || !Array.isArray(content?.rules?.action_types))
    problem('connect', 'rule_text', 'Invalid review policy content');
  const held = content?.rules?.action_types?.includes(a.action_type);
  const route = held ? 'require_approval' : 'allow';
  const meta = policy.effective_rule_metadata?.find(m => m.rule_id === id);
  if (held && (meta?.policy_revision !== revision || meta?.outcome_action !== route || !policy.matched_rules?.includes(id)))
    problem('connect', 'match', 'Matched rule or revision differs from policy text');
  if (!held && (policy.effective_rule_count !== 0 || !same(policy.matched_rules, [])))
    problem('connect', 'default', 'Expected an unmatched review rule for default allow');
  if ([b.route_decision, policy.effective_decision, x.obs.route_decision].some(v => v !== route))
    problem('connect', 'route', 'Decision disagrees with archived rule');
  const name = meta?.rule_name ?? db.names.get(revision);
  need({ context_revision: policy.context_revision, policy_version_id: policy.policy_version_id }, pos);
  return { rule_id: id, rule_name: name, rule_version: revision, rule_text: content?.rules };
}

// Check the Studio statement, subject, action identity and admission certificate.
function statement(row, expected, db) {
  const before = findings.length;
  const st = envelope(row.dsse_envelope, 'application/vnd.in-toto+json', db.proof, 'Studio proof', expected);
  const p = st.predicate ?? {}, b = p.proof_bundle ?? {}, a = b.action_envelope ?? {};
  const pos = p.position ?? expected, obs = p.observation ?? {};
  const problem = (check, code, text) => issue(check, code, text, pos);
  if (p.position !== expected || p.org_id !== db.scope.org_id || p.log_id !== db.scope.log_id)
    problem('missing', 'position', 'Expected position ' + expected + ' in selected log');
  if (digest(st) !== row.payload_sha256 || row.proof_signing !== 'signed' || row.schema_version !== 'osuite.native_proof.v2')
    problem('altered', 'statement', 'Invalid proof header or payload hash');
  if (st._type !== 'https://in-toto.io/Statement/v1' || st.predicateType !== 'https://osuite.ai/attestations/native-tool/v2')
    problem('altered', 'schema', 'Unexpected statement type');
  if (row.runtime_signing !== 'signed' || a.runtime_family !== 'sdk_tool_runtime' || a.adapter_mode !== 'sdk_wrapper')
    problem('altered', 'runtime', 'Unexpected runtime or signature status');
  for (const part of [b.execution, b.outcome])
    if (part?.timestamp_end !== obs.timestamp_end || part?.status !== obs.status)
      problem('connect', 'observation', 'Execution differs from observation');
  for (const k of ['action_id', 'org_id', 'agent_id'])
    if (a[k] !== p[k]) problem('altered', 'identity', 'Inconsistent ' + k);
  const root = manifest(b, b.outcome), c = b.action_certificate ?? {};
  if (root !== b.manifest?.digest || !same(st.subject, [{ name: p.action_id, digest: { sha256: root.slice(7) } }]))
    problem('altered', 'manifest', 'Manifest or subject digest mismatch');
  if (!certificate(c) || !same(c.policy_snapshot, b.policy_snapshot) || c.route_decision !== b.route_decision)
    problem('altered', 'admission', 'Invalid admission certificate or policy snapshot');
  need({ position: p.position, action_envelope: b.action_envelope, input_summary: a.input_summary, created_at: p.created_at }, pos);
  return { p, b, a, obs, pos, problem, trusted: findings.length === before,
    res: a.native_resource ?? {}, admitted: c.action_envelope ?? {} };
}

// Reconstruct the MCP arguments, operation identifier and SDK binding from signed fields.
function invocation(x, db) {
  const { p, a, admitted, res, pos, problem } = x;
  let summary = {};
  try { summary = JSON.parse(a.input_summary) ?? {}; } catch {}
  const { osuite_native_call: marker = {}, runtime_family, adapter_mode, ...args } = summary;
  const tool = a.action_type, hash = inputHash(tool, args);
  need({ ticket: args.ticket, pool: args.pool, input_digest: marker.input_digest, resource_id: res.resource_id }, pos);
  if (tool === 'resize_pool') need({ nodes: args.nodes }, pos);
  if (!['resize_pool', 'delete_pool'].includes(tool) || a.declared_goal !== tool || admitted.action_type !== tool)
    problem('connect', 'tool', 'Inconsistent fleet tool');
  const { input_digest, ...nativeResource } = res;
  const description = { action_type: tool, declared_goal: tool, systems_touched: [res.resource_id],
    reversible: true, input_summary: args };
  const binding_digest = digest({ name: tool, revision: 'fleet-v1', description, nativeResource });
  const operation_digest = sha(String(args.ticket));
  if (!same(a.target_systems, description.systems_touched) || a.estimated_reversibility !== 'reversible')
    problem('connect', 'mapping', 'Tool description differs from binding');
  if (admitted.input_summary !== a.input_summary || !same(admitted.native_resource, res) || admitted.action_id !== p.action_id)
    problem('connect', 'admission', 'Admission differs from registered input');
  if (input_digest !== hash || marker.input_digest !== hash || marker.binding_digest !== binding_digest)
    problem('connect', 'digest', 'Tool input or mapping digest mismatch');
  if (marker.operation_digest !== operation_digest || marker.schema_version !== 'osuite.native_tool_call.v1')
    problem('connect', 'operation', 'Operation does not bind this ticket');
  const signing = a.native_runtime_signing ?? {};
  const key = db.runtime.agent_id === p.agent_id ? db.runtimeKey : null;
  const call = envelope(signing.dsse_envelope, 'application/vnd.osuite.native-runtime-call+json', key, 'runtime', pos);
  const expected = { schema_version: 'osuite.native_runtime_call.v1', org_id: p.org_id, action_id: p.action_id,
    agent_id: p.agent_id, input_digest: hash, binding_digest, operation_digest };
  if (signing.status !== 'signed' || !same(call, expected)) problem('connect', 'runtime', 'Executor registered different input');
  return { tool, args, hash };
}

// Verify the vote, including its single-action scope, or identify a default allow.
function decision(x, rule, people) {
  const { p, b, a, obs, hash, problem } = x, votes = b.approval_receipts ?? [];
  if (b.route_decision === 'allow') {
    if (votes.length || obs.approval_decision !== null) problem('connect', 'automatic', 'Unexpected human vote');
    return { authority: 'rule', decided_by: b.policy_snapshot?.policy_version_id, decided_by_name: 'Studio default allow',
      decided_at: p.created_at, reason: a.action_type + ' is outside the review rule.' };
  }
  const { receipt_hash, ...v } = votes[0] ?? {}, denied = v.decision === 'deny';
  if (receipt_hash !== digest(v) || !same(a.approval_context?.receipts, votes))
    problem('altered', 'vote_hash', 'Approval receipt hash or linked vote differs');
  if (votes.length !== 1 || v.actor_type !== 'human_approver' || v.source !== 'workspace')
    problem('connect', 'reviewer', 'Expected a Studio reviewer');
  if (v.action_id !== p.action_id || v.tool_input_digest !== hash || a.tool_input_digest !== hash)
    problem('connect', 'approval_input', 'Approval does not cover this action and input');
  const scope = { action_id: p.action_id, canonical_fingerprint: a.cava?.fingerprint, kind: 'single_action', reusable: false };
  if (v.workflow_state !== (denied ? 'denied' : 'approved') || v.canonical_fingerprint !== scope.canonical_fingerprint)
    problem('connect', 'vote', 'Vote state or action fingerprint differs');
  if (!same(scope, v.approval_scope) || v.policy_id !== b.policy_snapshot?.policy_version_id)
    problem('connect', 'approval_scope', 'Vote scope or policy differs');
  if (v.decision !== obs.approval_decision || v.decision !== (denied ? 'deny' : 'allow'))
    problem('connect', 'decision', 'Conflicting approval decisions');
  const matches = people.filter(person => person.id === v.actor_id);
  return { authority: denied ? 'denied' : 'person', decided_by: v.actor_id,
    decided_by_name: matches.length === 1 ? matches[0].name : null, decided_at: v.decided_at, reason: v.reason };
}

// Check target signatures with a schema prefix and the pinned fleet key.
function targetSigned(data, schema, db) {
  const c = data?.claims;
  if (c?.schema_version !== schema || c.org_id !== db.scope.org_id) return false;
  if (c.resource_id !== db.owner.resource_id || c.key_id !== fingerprint(db.ownerKey)) return false;
  return signed(db.ownerKey, Buffer.from(schema + '\n' + canonical(c)), data.signature);
}
function auditLog(file, db) {
  const log = file.claims, seen = new Set();
  const start = findings.length;
  if (!targetSigned(file, 'fleet.audit.v1', db)) issue('altered', 'audit_signature', 'Invalid target audit signature');
  if (!iso(log.started_at) || !iso(log.ended_at) || log.started_at > log.ended_at)
    issue('connect', 'interval', 'Invalid audit interval');
  if (log.entries.length !== log.count) issue('missing', 'audit_count', 'Target count differs');
  let last = log.started_at;
  for (const [i, e] of log.entries.entries()) {
    if (e.sequence !== i + 1 || !e.reference || seen.has(e.reference)) issue('missing', 'sequence', 'Invalid audit row ' + (i + 1));
    if (!iso(e.time) || e.time < last || e.time > log.ended_at) issue('connect', 'time', 'Invalid audit time');
    if (inputHash(e.tool, e.arguments) !== e.input_digest) issue('altered', 'audit_input', 'Target input digest differs');
    seen.add(e.reference);
    last = e.time;
  }
  return { ...log, valid: findings.length === start };
}

// A denial needs a matching refusal and a signed interval with no write.
function targetResult(x, r, db) {
  const { b, p, pos, obs, res, hash, problem } = x, log = db.audit;
  const { native_owner_receipt: receipt, native_owner_closure: close, ...prior } = b.outcome ?? {};
  const rows = log.entries.filter(e => e.action_id === p.action_id || e.arguments?.ticket === x.args.ticket);
  const bad = text => problem('connect', 'target', text);
  if (res.resource_id !== log.resource_id || res.key_id !== log.key_id) bad('Audit covers a different resource');
  if (log.started_at > r.requested_at || log.ended_at < obs.timestamp_end) bad('Audit does not cover the call');
  if (r.authority === 'denied') {
    if (obs.status !== 'failed' || prior.non_execution?.source !== 'approver') bad('No Studio non-execution finding');
    const refusal = prior.non_execution ?? {};
    if (rows.length) problem('missing', 'denied_write', 'Target logged a write for a denied request');
    if (rows.length || receipt || close || refusal.decision !== 'deny') bad('Refusal conflicts with target evidence');
    if (refusal.input_digest !== hash || refusal.action_id !== r.action_id || refusal.actor_id !== r.decided_by)
      bad('Refusal identifies a different call or actor');
    if (refusal.decided_at !== r.decided_at || refusal.reason !== r.reason) bad('Refusal time or reason differs');
    return 'not_applied';
  }
  // Rebuild the pre-receipt manifest and bind the observation to the target finding.
  const c = receipt?.claims ?? {}, previous = manifest(b, prior);
  need({ native_owner_receipt: receipt, native_owner_closure: close, receipt_id: c.receipt_id }, pos);
  if (!targetSigned(receipt, 'osuite.native_owner_receipt.v2', db))
    problem('altered', 'receipt', 'Invalid target receipt signature or scope');
  if (c.action_id !== p.action_id || c.input_digest !== hash || c.schema_version !== res.receipt_schema)
    bad('Target signed a different input or action');
  if (c.previous_proof_digest !== previous || close?.previous_proof_digest !== previous)
    problem('altered', 'previous', 'Previous manifest digest differs');
  if (close?.closed_by?.resource_id !== res.resource_id || close?.authentication?.key_id !== res.key_id)
    bad('Closure identifies a different target');
  if (digest(obs) !== c.observation_digest || !same(close?.original, obs)) bad('Target observation differs');
  if (!iso(c.observed_at) || c.observed_at < obs.timestamp_end || c.observed_at > log.ended_at) bad('Invalid receipt time');
  if (close?.source !== 'resource_owner' || close?.authentication?.method !== 'ed25519') bad('Unexpected owner authentication');
  if (c.complete !== true || c.final !== true) bad('Target did not give a final answer');
  const applied = c.outcome === 'committed';
  if (rows.length !== Number(applied)) problem('missing', 'writes', 'Write count differs from target receipt');
  if (!applied) {
    if (c.outcome !== 'absent' || c.resource_reference !== null) bad('No confirmed absence');
    return 'not_applied';
  }
  need({ target_reference: c.resource_reference }, pos);
  const row = rows[0] ?? {};
  if (row.reference !== c.resource_reference || row.action_id !== p.action_id || row.input_digest !== hash)
    bad('Target write differs from signed call or reference');
  if (!(r.decided_at < row.time && row.time <= obs.timestamp_end)) bad('Write must follow decision within the call');
  return 'applied';
}

// Consume each host write once. A read has no Studio registration.
function inspect(x, db) {
  const start = findings.length;
  Object.assign(x, invocation(x, db));
  const { p, obs, pos, problem } = x, rule = policyFor(x, db);
  const r = { position: p.position, action_id: p.action_id, agent: p.agent_id, tool: x.tool, arguments: x.args,
    requested_at: obs.timestamp_start, ...decision(x, rule, db.people), ...rule };
  need(r, pos);
  if (![r.requested_at, p.created_at, r.decided_at, obs.timestamp_end].every(iso)) problem('connect', 'date', 'Invalid timestamp');
  if (r.requested_at > p.created_at || p.created_at > r.decided_at || r.decided_at > obs.timestamp_end)
    problem('connect', 'time', 'Invalid request or decision order');
  const effect = targetResult(x, r, db);
  if (!x.trusted || !db.audit.valid || findings.slice(start).some(f => f.check !== 'export')) {
    r.effect = 'unknown';
    problem('connect', 'unknown', 'No verified target conclusion');
  } else r.effect = effect;
  if (db.ids.has(p.action_id)) problem('missing', 'duplicate', 'Repeated action');
  db.ids.add(p.action_id);
  const session = db.run.sessions.find(s => s.started_at <= r.requested_at && s.ended_at >= obs.timestamp_end);
  const i = db.writes.findIndex(c => c.session === session?.id && c.tool === r.tool && same(c.arguments, r.arguments));
  if (i < 0) problem('missing', 'call', 'No corresponding host call');
  else db.writes.splice(i, 1);
  r.target_reference = r.effect === 'applied' ? x.b.outcome.native_owner_receipt.claims.resource_reference : null;
  records.push(Object.fromEntries(Object.entries(r).map(([k, v]) => [k, v ?? null])));
}

// Reject unreadable input before looking at the signatures.
function main([dir, ...options]) {
  const usage = 'Usage: node verify.mjs DIR [--audit FILE] [--json|--csv]';
  let file, mode;
  if (!dir || dir.startsWith('--')) throw Error(usage);
  while (options.length) {
    const flag = options.shift();
    if (flag === '--audit' && !file && options[0] && !options[0].startsWith('--')) file = options.shift();
    else if (['--json', '--csv'].includes(flag) && !mode) mode = flag;
    else throw Error(usage);
  }
  function read(name, valid = object, parse = JSON.parse, path = join(dir, name)) {
    try {
      const data = parse(readFileSync(path, 'utf8'));
      if (valid(data)) return data;
    } catch {}
    throw Error('Cannot read or parse ' + name);
  }
  const pack = read('records.json', v => v.schema_version === 'osuite.native_proof_package.v2' && list(v.records));
  const scope = read('scope.json', v => Number.isSafeInteger(v.first_position) && Number.isSafeInteger(v.last_position));
  const keys = read('trust/keys.json'), witness = read('trust/witness.pub.pem', k => k?.asymmetricKeyType === 'ed25519', publicKey);
  const proof = pin(publicKey(keys.proof), 'Studio proof'), cp = pin(publicKey(keys.checkpoint), 'Studio checkpoint');
  const owner = keys.owners?.[0] ?? {}, runtime = keys.runtimes?.[0] ?? {};
  const ownerKey = pin(publicKey(owner.public_key), 'fleet'), runtimeKey = pin(publicKey(runtime.public_key), 'executor', 'rsa');
  if (new Set([proof, cp, witness, ownerKey].map(fingerprint)).size !== 4) issue('altered', 'roles', 'Signing roles share keys');
  const count = checkpoint(pack.records, scope, read('checkpoint.json'), witness, cp);
  const policies = read('policies.json', v => list(v.records) && list(v.content) && Array.isArray(v.missing));
  const run = read('run.json', v => list(v.sessions)), calls = read('agent-calls.json', list);
  // Check that the host timeline brackets the two shifts and the rule change.
  const [first, second] = run.sessions;
  if (run.first_position !== scope.first_position) issue('missing', 'start', 'Host and Studio start positions differ');
  const times = [run.started_at, first?.started_at, first?.ended_at, run.rule_changed_at,
    second?.started_at, second?.ended_at, run.ended_at];
  if (run.sessions.length !== 2 || !times.every(iso) || !same(times, [...times].sort()))
    issue('connect', 'sessions', 'Invalid shift or rule change times');
  for (const c of calls) need({ session: c.session, tool: c.tool, arguments: c.arguments, status: c.status });
  const db = { ...archive(policies), proof, scope, owner, ownerKey, runtime, runtimeKey, run, people: read('people.json', list),
    writes: calls.filter(c => c.tool !== 'list_pools'), names: new Map(), ids: new Set() };
  const auditName = file ? basename(file) : 'audit.json';
  db.audit = auditLog(read(auditName, v => list(v.claims.entries), JSON.parse, file), db);
  // Resolve display names from matched signed metadata for the same rule revision.
  const rows = pack.records.map((row, i) => statement(row, scope.first_position + i, db));
  for (const x of rows) for (const m of x.b.policy_snapshot?.effective_rule_metadata ?? []) db.names.set(m.policy_revision, m.rule_name);
  for (const x of rows) inspect(x, db);
  for (const c of db.writes) issue('missing', 'extra_call', 'Unregistered host call ' + c.arguments?.ticket);
  for (const e of db.audit.entries) if (!db.ids.has(e.action_id))
    issue('missing', 'unregistered', 'Target entry ' + e.sequence + ' has no registration for ' + e.arguments?.ticket);
  // Report each check separately, including the sources needed for a later review.
  const summaries = {
    export: records.length + ' records checked for decision, input and effect fields.',
    connect: 'Compared admission, executor, review, policy text, decision times and target results.',
    missing: 'Positions ' + scope.first_position + ' to ' + scope.last_position + ', witnessed count ' + count +
      ', ' + calls.length + ' host calls and ' + db.audit.entries.length + ' target writes.',
    altered: 'Checked signatures, ordered hashes, policy digests and receipts.',
    after_exit: 'Used records.json, checkpoint.json, scope.json, policies.json, people.json, run.json, agent-calls.json, ' +
      auditName + ', trust/keys.json and trust/witness.pub.pem. Obtain proof and checkpoint keys from Studio, ' +
      'RSA from the executor operator, audit and receipt key from the fleet operator and witness key from the custodian.'
  };
  const checks = {};
  for (const [k, summary] of Object.entries(summaries)) checks[k] = { ok: !findings.some(f => f.check === k), summary };
  const ok = !findings.length;
  if (mode === '--json') console.log(JSON.stringify({ ok, checks, records, findings }));
  else if (mode === '--csv') {
    const quote = x => '"' + String(object(x) ? JSON.stringify(x) : x ?? '').replaceAll('"', '""') + '"';
    const fields = Object.keys(records[0] ?? {});
    console.log(fields.join(','));
    for (const r of records) console.log(fields.map(k => quote(r[k])).join(','));
  } else {
    for (const [k, c] of Object.entries(checks)) console.log(labels[k], c.ok ? 'OK' : 'Issue', c.summary);
    for (const r of records) console.log('#' + r.position, r.tool, JSON.stringify(r.arguments), r.authority, r.reason, r.effect);
    for (const f of findings) console.log(labels[f.check], f.position ?? '-', f.code, f.text);
  }
  process.exitCode = ok ? 0 : 1;
}
try { main(process.argv.slice(2)); }
catch (e) {
  console.error((e.constructor === Error ? e.message : 'Invalid evidence format').replace(/[\r\n]+/g, ' '));
  process.exitCode = 2;
}
