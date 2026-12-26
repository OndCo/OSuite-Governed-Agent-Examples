import { spawnSync } from 'node:child_process';
import { cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const source = resolve(process.argv[2] ?? join(import.meta.dirname, 'run'));
const labels = { export: 'Export', connect: 'Connect', missing: 'Missing', altered: 'Altered', after_exit: 'After Exit' };
function inspect(dir) {
  const result = spawnSync(process.execPath, [join(import.meta.dirname, 'verify.mjs'), dir, '--json'], { encoding: 'utf8' });
  if (![0, 1].includes(result.status)) throw Error(result.stderr || 'Verifier failed');
  return JSON.parse(result.stdout);
}
const baseline = inspect(source);
if (!baseline.ok) throw Error('Use an intact sample as the starting point');

// Each experiment uses a fresh copy. Never re-sign the modified evidence.
function test(label, file, edit, expected = true) {
  const temp = mkdtempSync(join(tmpdir(), 'fleet-test-'));
  try {
    const dir = join(temp, 'sample');
    cpSync(source, dir, { recursive: true });
    const path = join(dir, file + '.json');
    const value = JSON.parse(readFileSync(path, 'utf8'));
    const before = JSON.stringify(value);
    edit(value);
    if (JSON.stringify(value) === before) throw Error('No change in ' + label);
    writeFileSync(path, JSON.stringify(value));
    const report = inspect(dir);
    const failed = Object.keys(labels).filter(k => !report.checks[k].ok);
    console.log(label + ' -> ' + (report.ok ? 'not detected' : failed.map(k => labels[k]).join(', ')));
    if (report.ok === expected) process.exitCode = 1;
  } finally { rmSync(temp, { recursive: true, force: true }); }
}

const index = ticket => baseline.records.findIndex(r => r.arguments.ticket === ticket);
function change(label, ticket, edit) {
  test(label, 'records', pack => {
    const e = pack.records[index(ticket)].dsse_envelope;
    const st = JSON.parse(Buffer.from(e.payload, 'base64'));
    edit(st.predicate.proof_bundle);
    e.payload = Buffer.from(JSON.stringify(st)).toString('base64');
  });
}
const resize = 'CHG-101', refusal = 'CHG-102';
change('Turn the approved resize into a deletion', resize, b => { b.action_envelope.action_type = 'delete_pool'; });
change('Change six nodes to one', resize, b => {
  const args = JSON.parse(b.action_envelope.input_summary);
  args.nodes = 1;
  b.action_envelope.input_summary = JSON.stringify(args);
});
change('Replace the reviewer', resize, b => { b.approval_receipts[0].actor_id = 'usr_other'; });
change('Reverse the refusal', refusal, b => { b.approval_receipts[0].decision = 'allow'; });
change('Erase the refusal reason', refusal, b => { delete b.approval_receipts[0].reason; });
change('Erase the executor signature', resize, b => { b.action_envelope.native_runtime_signing.dsse_envelope.signatures = []; });
change('Remove the target receipt', 'CHG-104', b => { delete b.outcome.native_owner_receipt; });
change('Claim a lost request took effect', 'CHG-105', b => { b.outcome.native_owner_receipt.claims.outcome = 'committed'; });
test('Remove the refusal', 'records', p => p.records.splice(index(refusal), 1));
test('Remove the last record', 'records', p => p.records.pop());
test('Swap two positions', 'records', p => { [p.records[0], p.records[1]] = [p.records[1], p.records[0]]; });
test('Repeat a record', 'records', p => p.records.push(p.records[0]));
test('Strip the Studio signature', 'records', p => { p.records[0].dsse_envelope.signatures = []; });
test('Replace the rule text', 'policies', p => {
  const version = baseline.records[index(resize)].rule_version;
  p.content.find(c => c.revision === version).content.rules = { action_types: ['delete_pool'] };
});
test('Remove one policy context', 'policies', p => p.records.pop());
test('Shorten the declared range', 'scope', s => s.last_position--);
test('Remove the custodian signature', 'checkpoint', c => { c.signatures = []; });
test('Remove the fleet key', 'trust/keys', k => { k.owners = []; });
test('Drop one target write', 'audit', a => a.claims.entries.pop());
test('Duplicate one target write', 'audit', a => a.claims.entries.push(a.claims.entries[0]));
test('Change the audit end time', 'audit', a => { a.claims.ended_at = a.claims.started_at; });
test('Add a host write call', 'agent-calls', calls => calls.push(calls.find(c => c.tool === 'resize_pool')));
test('Remove a host write call', 'agent-calls', calls => calls.splice(calls.findIndex(c => c.tool === 'delete_pool'), 1));
test('Rename a reviewer in the unsigned directory', 'people', people => {
  people.find(p => p.id === baseline.records[index(resize)].decided_by).name = 'Different display name';
}, false);
