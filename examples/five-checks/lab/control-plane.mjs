import { createServer } from 'node:http';
import { createHash, generateKeyPairSync, randomUUID, sign } from 'node:crypto';
import { parseArgs } from 'node:util';

const { values: faults } = parseArgs({ options: {
  'drop-before': { type: 'string' }, 'drop-after': { type: 'string' }
}});
const { FLEET_TOKEN, DIRECT_TOKEN, RESOURCE_ID: resource_id, ORG_ID: org_id } = process.env;
if (!FLEET_TOKEN || !DIRECT_TOKEN || DIRECT_TOKEN === FLEET_TOKEN || !resource_id || !org_id)
  throw Error('Set separate target credentials and resource scope');
const now = () => new Date().toISOString();
const started_at = now();
const { privateKey, publicKey } = generateKeyPairSync('ed25519');
const der = publicKey.export({ type: 'spki', format: 'der' });
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const key_id = sha(der);
const owner = { resource_id, public_key: der.toString('base64') };
function canonical(v) {
  if (Array.isArray(v)) return '[' + v.map(canonical).join(',') + ']';
  if (!v || typeof v !== 'object') return JSON.stringify(v);
  return '{' + Object.keys(v).sort().map(k => JSON.stringify(k) + ':' + canonical(v[k])).join(',') + '}';
}
function signed(claims) {
  const message = Buffer.from(claims.schema_version + '\n' + canonical(claims));
  return { claims, signature: sign(null, message, privateKey).toString('base64') };
}

const pools = new Map([
  ['batch-a', { nodes: 12, jobs: ['analytics'] }], ['idle-c', { nodes: 3, jobs: [] }],
  ['web', { nodes: 8, jobs: ['frontend'] }], ['build', { nodes: 10, jobs: ['ci'] }],
  ['batch-b', { nodes: 9, jobs: ['etl'] }], ['old-d', { nodes: 2, jobs: [] }]
]);
const retired = new Map(), entries = [], writes = new Map(), closed = new Map();
function check(ok) { if (!ok) throw Error('Invalid request or closed action'); }
function scoped(s) {
  check(s.resource_id === resource_id && s.org_id === org_id && s.key_id === key_id);
  check(/^act_[a-f0-9]{64}$/.test(s.action_id) && /^[a-f0-9]{64}$/.test(s.input_digest));
}

// Read and fence in one event loop turn. Conflicting lookups never get an absence receipt.
function lookup(s) {
  scoped(s);
  const { action_id, input_digest, previous_proof_digest, observation_digest, schema_version } = s;
  check(schema_version === 'osuite.native_owner_receipt.v2');
  check(/^sha256:[a-f0-9]{64}$/.test(previous_proof_digest) && /^[a-f0-9]{64}$/.test(observation_digest));
  const old = closed.get(action_id);
  if (old) {
    check(Object.keys(s).every(k => s[k] === old.claims[k]));
    return old;
  }
  const row = writes.get(action_id);
  check(!row || row.input_digest === input_digest);
  const receipt = signed({ schema_version, org_id, resource_id, key_id, action_id, input_digest,
    previous_proof_digest, observation_digest, receipt_id: randomUUID(), observed_at: now(),
    complete: true, final: true, outcome: row ? 'committed' : 'absent', resource_reference: row?.reference ?? null });
  closed.set(action_id, receipt);
  return receipt;
}

function change({ tool, arguments: args, scope }, direct) {
  check(['resize_pool', 'delete_pool', ...(direct ? ['restore_pool'] : [])].includes(tool) && /^CHG-\d+$/.test(args.ticket));
  const input_digest = sha(canonical({ tool_name: tool, tool_input: args }));
  if (!direct) { scoped(scope); check(scope.input_digest === input_digest); }
  const action_id = direct ? 'manual-' + randomUUID() : scope.action_id;
  check(!closed.has(action_id));
  const old = writes.get(action_id);
  if (old) { check(old.input_digest === input_digest); return old; }
  const before = pools.get(args.pool) ?? null;
  check(tool === 'restore_pool' ? !before && retired.has(args.pool) : before);
  let after = null;
  if (tool === 'resize_pool') {
    check(Number.isSafeInteger(args.nodes) && args.nodes >= 1);
    after = { ...before, nodes: args.nodes };
    pools.set(args.pool, after);
  } else if (tool === 'delete_pool') {
    retired.set(args.pool, before);
    pools.delete(args.pool);
  } else {
    after = retired.get(args.pool);
    pools.set(args.pool, after);
    retired.delete(args.pool);
  }
  const row = { sequence: entries.length + 1, reference: 'change-' + randomUUID(), time: now(),
    action_id, direct, tool, arguments: args, input_digest, before, after };
  writes.set(action_id, row);
  entries.push(row);
  return row;
}

const server = createServer(async (req, res) => {
  const send = data => res.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify(data));
  const direct = req.url === '/direct';
  if (req.headers.authorization !== 'Bearer ' + (direct ? DIRECT_TOKEN : FLEET_TOKEN))
    return res.writeHead(403).end();
  try {
    if (req.method === 'GET' && req.url === '/pools') return send(Object.fromEntries(pools));
    if (req.method === 'GET' && req.url === '/audit')
      return send(signed({ schema_version: 'fleet.audit.v1', resource_id, org_id, key_id,
        started_at, ended_at: now(), count: entries.length, entries }));
    check(req.method === 'POST');
    let text = '';
    for await (const chunk of req) { text += chunk; check(text.length <= 16384); }
    const body = JSON.parse(text);
    if (req.url === '/receipt') return send(lookup(body));
    check(direct || req.url === '/change' && body.arguments.ticket === req.headers['x-ticket']);
    const row = change(body, direct);
    if (!direct && faults['drop-after'] === row.arguments.ticket) return res.destroy();
    send({ reference: row.reference });
  } catch { res.writeHead(409).end(); }
});

// The sender waits for HTTP 100 before sending any change data.
server.on('checkContinue', (req, res) => {
  if (req.url === '/change' && faults['drop-before'] && req.headers['x-ticket'] === faults['drop-before'])
    return res.destroy();
  res.writeContinue();
  server.emit('request', req, res);
});
server.listen(0, '127.0.0.1', () => process.send({ port: server.address().port, owner }));
process.on('disconnect', () => server.close());
