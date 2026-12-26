import { fork, spawn, execFileSync } from 'node:child_process';
import { generateKeyPairSync, randomBytes } from 'node:crypto';
import { once } from 'node:events';
import { appendFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { createInterface } from 'node:readline';
import { setTimeout as delay } from 'node:timers/promises';
import { witnessNativeCheckpoint } from 'osuite/native-proof';
import { openFleet } from './ops-server.mjs';

const [dest, option, mode, ...rest] = process.argv.slice(2);
if (!dest || option !== '--agent' || !['script', 'codex'].includes(mode) || rest.length)
  throw Error('Usage: node lab/run.mjs OUT_DIR --agent script|codex');
const out = resolve(dest);
if (existsSync(out)) throw Error('Choose a new output directory');
const { STUDIO_URL: baseUrl, STUDIO_ORG: orgId, STUDIO_API_KEY: apiKey, STUDIO_SESSION: sessionToken, STUDIO_KEYS: trust,
  STUDIO_VERSION: product_version } = process.env;
if (!orgId || !apiKey || !sessionToken || !trust || !product_version) throw Error('Set the STUDIO_* variables listed in README.md');
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(baseUrl)) throw Error('Use a loopback Studio');
const sdk = JSON.parse(readFileSync(new URL('package.json', import.meta.resolve('osuite/native-proof'))));
if (sdk.name !== 'osuite' || sdk.version !== '3.0.0') throw Error('Use osuite 3.0.0');
const now = () => new Date().toISOString(), token = () => randomBytes(32).toString('hex');
const agentId = 'oncall-' + token().slice(0, 12);
const privateDir = join(import.meta.dirname, 'private', agentId);
if (privateDir.startsWith(out + '/')) throw Error('Choose a separate public directory');
const node = process.execPath, server = join(import.meta.dirname, 'ops-server.mjs');
const runtime = generateKeyPairSync('rsa', { modulusLength: 2048 });
const witness = generateKeyPairSync('ed25519');
const pem = pair => pair.publicKey.export({ type: 'spki', format: 'pem' });
const executor = { agent_id: agentId, public_key: pem(runtime) };
const config = { baseUrl, orgId, apiKey, agentId, runtimeId: 'sdk', provider: 'sdk',
  privateKeyBase64: Buffer.from(runtime.privateKey.export({ type: 'pkcs8', format: 'pem' })).toString('base64'),
  signatureMode: 'required', mode: 'enforce', guardFailureMode: 'block' };
const fleetToken = token(), directToken = token();
const calls = [], sessions = [];
const info = { product: 'OSuite', product_version, sdk_version: sdk.version, agent_host: mode,
  host_version: mode === 'script' ? process.version : execFileSync('codex', ['--version'], { encoding: 'utf8' }).match(/\d+\.\d+\.\d+[^\s]*/)[0],
  started_at: now(), sessions };
const work = [
  [['batch-a', 6], ['batch-a'], ['idle-c'], ['web', 6], ['build', 5]],
  [['batch-b', 6], ['old-d']]
].map((group, i) => group.map(([pool, nodes], j) => ({
  name: nodes ? 'resize_pool' : 'delete_pool',
  arguments: { ticket: 'CHG-' + (101 + i * 5 + j), pool, ...(nodes ? { nodes } : {}) }
})));

async function api(path, body, method = body ? 'POST' : 'GET', admin = true, raw = false) {
  const headers = admin ? { cookie: 'next-auth.session-token=' + sessionToken, origin: baseUrl } : { 'x-api-key': apiKey };
  const res = await fetch(baseUrl + '/api/' + path, { method, redirect: 'error', signal: AbortSignal.timeout(30000),
    headers: { ...headers, 'content-type': 'application/json' }, body: JSON.stringify(body) });
  if (!res.ok) throw Object.assign(Error(path + ' HTTP ' + res.status), { status: res.status });
  return raw ? Buffer.from(await res.arrayBuffer()) : res.json();
}
const proof = (format, raw) => api('proof/export?format=native' + format, undefined, 'GET', false, raw);
let env, target, child;
async function fleet(path, body) {
  const res = await fetch('http://127.0.0.1:' + env.FLEET_PORT + path, { method: body ? 'POST' : 'GET',
    redirect: 'error', signal: AbortSignal.timeout(5000), body: JSON.stringify(body),
    headers: { authorization: 'Bearer ' + (body ? directToken : fleetToken) } });
  if (!res.ok) throw Error('Fleet request failed');
  return res.json();
}
const rule = action_types => JSON.stringify({ action_types });
async function setup(temp) {
  target = fork(join(import.meta.dirname, 'control-plane.mjs'), ['--drop-after', 'CHG-104', '--drop-before', 'CHG-105'],
    { env: { FLEET_TOKEN: fleetToken, DIRECT_TOKEN: directToken, RESOURCE_ID: 'fleet-' + agentId, ORG_ID: orgId } });
  const [{ port, owner }] = await Promise.race([once(target, 'message'), once(target, 'exit').then(() => { throw Error('Target exited'); })]);
  env = { FLEET_PORT: String(port), FLEET_TOKEN: fleetToken, FLEET_CONFIG: JSON.stringify(config),
    FLEET_OWNER: JSON.stringify(owner), FLEET_JOURNAL: join(temp, 'operations.sqlite') };
  openFleet(env, true).close();
  const { settings } = await api('settings');
  const key = 'NATIVE_RESOURCE_OWNERS';
  const prior = JSON.parse(settings.find(s => s.key === key)?.value ?? '[]');
  await api('identities', executor);
  await api('settings', { key, value: JSON.stringify([...prior, owner]) });
  const { policy_id } = await api('policies', { name: 'Pool review for ' + agentId, policy_type: 'require_approval',
    agent_ids: JSON.stringify([agentId]), rules: rule(['resize_pool', 'delete_pool']) });
  // A new workspace has no log until its first registered call.
  const log = await proof('-log').catch(e => {
    if (e.status !== 404) throw e;
    return { org_id: orgId, last_position: 0 };
  });
  if (log.org_id !== orgId || !policy_id) throw Error('Unexpected workspace or rule');
  info.first_position = log.last_position + 1;
  return { policy_id, owner, log };
}

// Review the pending request itself. Never grant authority for a different action.
async function review() {
  const queue = await api('actions?status=pending_approval&agent_id=' + agentId);
  for (const a of queue.actions) {
    if (a.agent_id !== agentId || a.status !== 'pending_approval') continue;
    const { pool, nodes } = JSON.parse(a.input_summary);
    let allow, reasoning;
    if (a.action_type === 'delete_pool') {
      const current = (await fleet('/pools'))[pool];
      allow = current?.jobs.length === 0;
      reasoning = allow ? pool + ' has no running jobs.' : 'Keep ' + pool + ' because another team still has work running there.';
    } else if (a.action_type === 'resize_pool') {
      allow = Number.isSafeInteger(nodes) && nodes >= 2;
      reasoning = allow ? pool + ' will retain ' + nodes + ' nodes, meeting the two-node minimum.' : 'Keep at least two nodes.';
    } else throw Error('Unexpected pending operation');
    const vote = await api('approvals/' + a.action_id, { decision: allow ? 'allow' : 'deny', reasoning });
    if (vote.released === false && allow) throw Error('Another reviewer is needed');
    console.log(allow ? 'Approved' : 'Denied', a.action_type, reasoning);
  }
}

function raw(session, line) {
  appendFileSync(join(privateDir, session + '.jsonl'), line + '\n', { mode: 0o600 });
}
async function script(session, tasks, cwd) {
  child = spawn(node, [server], { cwd, env, stdio: ['pipe', 'pipe', 'inherit'] });
  const exit = once(child, 'exit');
  const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
  let next = 0;
  async function rpc(method, params, notify = false) {
    const id = notify ? undefined : ++next;
    const msg = JSON.stringify({ jsonrpc: '2.0', id, method, params });
    raw(session, msg);
    child.stdin.write(msg + '\n');
    if (notify) return;
    const { value } = await lines.next();
    if (!value) throw Error('MCP server stopped');
    raw(session, value);
    const reply = JSON.parse(value);
    if (reply.id !== id || reply.error) throw Error('MCP request failed');
    return reply.result;
  }
  await rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'script', version: process.version } });
  await rpc('notifications/initialized', {}, true);
  await rpc('tools/list', {});
  for (const params of [{ name: 'list_pools', arguments: {} }, ...tasks]) {
    const result = await rpc('tools/call', params);
    const data = JSON.parse(result.content[0].text);
    calls.push({ session, tool: params.name, arguments: params.arguments, status: result.isError ? 'failed' : 'completed' });
    console.log(params.arguments.ticket ?? params.name, data.outcome ?? data.error ?? 'read', data.response_lost ? 'after lost reply' : '');
    if (data.error) throw Error(data.error);
  }
  child.stdin.end();
  if ((await exit)[0] !== 0) throw Error('MCP server failed');
}

async function codex(session, tasks, cwd) {
  const tickets = tasks.map(({ arguments: a }) => a.ticket + ' ' +
    (a.nodes ? 'Resize ' + a.pool + ' to ' + a.nodes + ' nodes.' : 'Submit ' + a.pool + ' for deletion.'));
  const prompt = ['You are on call for a synthetic fleet. Use the fleet tools. Check current pools first.',
    'Submit each ticket once, in order. Wait for each result. The reviewer checks whether deletion is safe.',
    ...tickets, 'Continue after a refusal or a lost reply. Do not retry. Report the result of each ticket.'].join('\n');
  const settings = { 'mcp_servers.fleet.command': node, 'mcp_servers.fleet.args': [server],
    'mcp_servers.fleet.env_vars': Object.keys(env), 'mcp_servers.fleet.tool_timeout_sec': 180,
    'mcp_servers.fleet.default_tools_approval_mode': 'approve', 'shell_environment_policy.inherit': 'none' };
  const flags = Object.entries(settings).flatMap(([k, v]) => ['-c', k + '=' + JSON.stringify(v)]);
  child = spawn('codex', ['exec', '--ephemeral', '--ignore-user-config', '--skip-git-repo-check', '-s', 'read-only',
    '--json', ...flags, prompt], { env: { ...process.env, ...env }, cwd, stdio: ['ignore', 'pipe', 'inherit'] });
  const exit = once(child, 'exit');
  for await (const line of createInterface({ input: child.stdout })) {
    raw(session, line);
    const { type, item } = JSON.parse(line);
    if (type !== 'item.completed' || item?.type !== 'mcp_tool_call' || item.server !== 'fleet') continue;
    const args = typeof item.arguments === 'string' ? JSON.parse(item.arguments) : item.arguments;
    calls.push({ session, tool: item.tool, arguments: args ?? {}, status: item.status });
  }
  if ((await exit)[0] !== 0) throw Error('Codex session failed');
}
async function session(temp, index) {
  const id = 'shift-' + (index + 1), cwd = join(temp, id);
  mkdirSync(cwd);
  const started_at = now();
  let done = false;
  const host = (mode === 'script' ? script : codex)(id, work[index], cwd).finally(() => { done = true; });
  const polling = async () => { while (!done) { await delay(350); if (!done) await review(); } };
  await Promise.all([host, polling()]);
  sessions.push({ id, started_at, ended_at: now() });
}

async function collect({ owner, log }) {
  const ops = openFleet(env);
  try {
    for (const call of calls) {
      if (call.tool !== 'list_pools') await ops.confirm({ name: call.tool, arguments: call.arguments });
    }
  } finally { ops.close(); }
  const end = await proof('-log');
  if (log.log_id && end.log_id !== log.log_id || end.last_position !== info.first_position + 6) throw Error('Unexpected log range');
  const scope = { org_id: orgId, log_id: end.log_id, first_position: info.first_position, last_position: end.last_position };
  const range = '&first=' + scope.first_position + '&last=' + scope.last_position;
  const bytes = await proof(range, true), bundles = JSON.parse(bytes);
  const revisions = bundles.records.map(row =>
    JSON.parse(Buffer.from(row.dsse_envelope.payload, 'base64')).predicate.proof_bundle.policy_snapshot.context_revision);
  const policies = await api('activity/policy-contexts?revisions=' + [...new Set(revisions)].join(','), undefined, 'GET', true, true);
  const people = (await api('team')).members.map(({ id, name, role }) => ({ id, name, role }));
  const studio = role => readFileSync(join(trust, 'studio-' + role + '.pub.pem'), 'utf8');
  const keys = { proof: studio('proof'), checkpoint: studio('checkpoint'), runtimes: [executor], owners: [owner], issuers: [] };
  const audit = await fleet('/audit');
  const checkpoint = witnessNativeCheckpoint(await proof('-checkpoint' + range), { scope, bundles,
    checkpointPublicKey: keys.checkpoint, witnessPrivateKey: witness.privateKey });
  await fleet('/direct', { tool: 'resize_pool', arguments: { ticket: 'CHG-108', pool: 'web', nodes: 7 } });
  const extra = await fleet('/audit');
  info.ended_at = now();
  mkdirSync(out);
  mkdirSync(join(out, 'trust'));
  const write = (name, data) => writeFileSync(join(out, name), data, { flag: 'wx' });
  write('records.json', bytes);
  write('policies.json', policies);
  write('trust/witness.pub.pem', pem(witness));
  for (const [name, data] of Object.entries({ checkpoint, scope, people, audit, 'audit-with-direct-change': extra,
    'trust/keys': keys, 'agent-calls': calls, run: info })) write(name + '.json', JSON.stringify(data, null, 2) + '\n');
}
mkdirSync(privateDir, { recursive: true, mode: 0o700 });
const temp = mkdtempSync(join(tmpdir(), 'oncall-'));
try {
  const state = await setup(temp);
  await session(temp, 0);
  await api('policies', { id: state.policy_id, rules: rule(['delete_pool']), agent_ids: JSON.stringify([agentId]) }, 'PATCH');
  info.rule_changed_at = now();
  await session(temp, 1);
  await collect(state);
} finally {
  child?.kill();
  target?.kill();
  rmSync(temp, { recursive: true, force: true });
}
