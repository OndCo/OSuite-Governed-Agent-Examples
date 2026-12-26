import { request } from 'node:http';
import { createInterface } from 'node:readline';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { createGovernedTools } from 'osuite/governed-tools';

const text = { type: 'string', minLength: 1 };
const inputs = { ticket: { ...text, pattern: '^CHG-[0-9]+$' }, pool: { ...text, pattern: '^[a-z][a-z0-9-]*$' } };
function tool(name, description, properties) {
  return { name, description, inputSchema: { type: 'object', properties,
    required: Object.keys(properties), additionalProperties: false } };
}
const tools = [
  tool('list_pools', 'Read current node counts and running jobs.', {}),
  tool('resize_pool', 'Set the node count for one pool under a change ticket.',
    { ...inputs, nodes: { type: 'integer', minimum: 1 } }),
  tool('delete_pool', 'Request removal of a pool. A reviewer checks for running jobs.', inputs)
];
function validate(name, args) {
  const schema = tools.find(t => t.name === name)?.inputSchema;
  if (!schema || !args || typeof args !== 'object' || Array.isArray(args)) return false;
  if (Object.keys(args).length !== schema.required.length) return false;
  return schema.required.every(k => {
    if (k === 'nodes') return Number.isSafeInteger(args.nodes) && args.nodes > 0;
    return typeof args[k] === 'string' && new RegExp(inputs[k].pattern).test(args[k]);
  });
}

export function openFleet(env, initializeJournal = false) {
  const config = JSON.parse(env.FLEET_CONFIG);
  const { resource_id: resourceId, public_key: publicKey } = JSON.parse(env.FLEET_OWNER);
  const root = 'http://127.0.0.1:' + Number(env.FLEET_PORT);
  const headers = { authorization: 'Bearer ' + env.FLEET_TOKEN, 'content-type': 'application/json' };
  async function read(path, body, signal) {
    const res = await fetch(root + path, { headers, method: body ? 'POST' : 'GET', redirect: 'error',
      body: JSON.stringify(body), signal: signal ?? AbortSignal.timeout(5000) });
    if (!res.ok) throw Error('Fleet read failed');
    return res.json();
  }
  const ownerReceipt = { resourceId, publicKey, schemaVersion: 'osuite.native_owner_receipt.v2',
    query: ({ operationId, signal, ...scope }) => read('/receipt', scope, signal) };
  const bindings = {};
  for (const { name } of tools.slice(1)) bindings[name] = {
    revision: 'fleet-v1', ownerReceipt,
    describe: args => ({ action_type: name, declared_goal: name, systems_touched: [resourceId],
      reversible: true, input_summary: args })
  };
  const sdk = createGovernedTools({ config, namespace: 'fleet', journalPath: env.FLEET_JOURNAL, initializeJournal, bindings });

  // Wait for the target to accept the headers before transmitting the write.
  function dispatch(params, scope) {
    return new Promise((resolve, reject) => {
      const body = JSON.stringify({ tool: params.name, arguments: params.arguments, scope });
      const req = request(root + '/change', { method: 'POST', signal: AbortSignal.timeout(8000),
        headers: { ...headers, expect: '100-continue', 'content-length': Buffer.byteLength(body),
          'x-ticket': params.arguments.ticket } }, res => {
        res.resume();
        res.on('error', reject);
        res.on('end', () => res.statusCode === 200 ? resolve({ received: true }) : reject(Error('Write failed')));
      });
      req.on('error', reject);
      req.once('continue', () => req.end(body));
      req.flushHeaders();
    });
  }
  async function refusal(actionId) {
    const response = await fetch(config.baseUrl + '/api/actions/' + encodeURIComponent(actionId), {
      headers: { 'x-api-key': config.apiKey }, redirect: 'error', signal: AbortSignal.timeout(5000) });
    const vote = (await response.json()).approval_receipts?.find(v => v.decision === 'deny');
    return { outcome: 'denied', reason: vote?.reason ?? 'Reviewer denied the request.' };
  }
  async function confirm(params) {
    for (let i = 0; i < 3; i++) {
      const result = await sdk.reconcile(params.arguments.ticket, params);
      if (result.outcome !== 'unknown')
        return { outcome: result.outcome === 'committed' ? 'applied' : 'not_applied',
          reference: result.ownerReceipt.claims.resource_reference };
      await delay(250);
    }
    return { outcome: 'unknown', message: 'No final target result. Do not retry.' };
  }
  async function call({ name, arguments: args = {} }) {
    if (!validate(name, args)) return { error: 'Invalid tool or arguments' };
    if (name === 'list_pools') return read('/pools');
    const params = { name, arguments: args };
    let uncertain = false;
    try {
      await sdk.run(args.ticket, params, dispatch, { waitMs: 90000, requireActionReadback: true });
    } catch (e) {
      if (e.code === 'POLICY_DENIED') return refusal(e.status.actionId);
      if (!['OUTCOME_UNKNOWN', 'ALREADY_COMPLETED'].includes(e.code)) throw e;
      uncertain = true;
    }
    return { ...await confirm(params), response_lost: uncertain };
  }
  return { call, confirm, close: () => sdk.close() };
}

async function serve() {
  const fleet = openFleet(process.env);
  const send = value => process.stdout.write(JSON.stringify({ jsonrpc: '2.0', ...value }) + '\n');
  async function handle({ id, method, params }) {
    if (id === undefined) return;
    if (method === 'initialize') return send({ id, result: { protocolVersion: params.protocolVersion,
      capabilities: { tools: {} }, serverInfo: { name: 'fleet', version: '1.0.0' } } });
    if (method === 'ping') return send({ id, result: {} });
    if (method === 'tools/list') return send({ id, result: { tools } });
    if (method !== 'tools/call') return send({ id, error: { code: -32601, message: 'Unknown method' } });
    let result;
    try { result = await fleet.call(params); }
    catch (e) { result = { error: e.code ?? 'Tool failed' }; }
    send({ id, result: { content: [{ type: 'text', text: JSON.stringify(result) }],
      isError: !!result.error || result.outcome === 'unknown' } });
  }
  try {
    for await (const line of createInterface({ input: process.stdin })) {
      try { await handle(JSON.parse(line)); }
      catch { send({ id: null, error: { code: -32700, message: 'Invalid request' } }); }
    }
  } finally { fleet.close(); }
}
if (process.argv[1] === fileURLToPath(import.meta.url)) await serve();
