import assert from 'node:assert/strict'
import { test } from 'node:test'
import { check, readRecords } from './check.mjs'
import { defineCheck, need, records } from '../records.mjs'

const now = '2026-06-06T15:00:00Z'
const args = { return_id: 'RT-18', hire_id: 'HQ-42', crates: 5, cents: 2500 }
const events = await readRecords()
const request = { action: 'issue_credit', arguments: args, events, now }
const change = (type, patch) => events.map(e => e.type === type ? { ...e, ...patch } : e)
const add = (type, patch = {}) => [...events, { type, at: now, hire_id: args.hire_id, ...patch }]
const otherCredit = { return_id: 'RT-19', crates: 1, cents: 500 }

function example(name, decision, changes = {}) {
  test(name, async () => {
    const result = await check({ ...request, ...changes })
    assert.equal(result.decision, decision, result.reason)
    assert.ok(result.reason.trim() && result.reason.length <= 300)
  })
}

example('1. The amount matches the revised slip', 'allow', {
  events: add('credit_slip', { ...args, cents: 2450 }), arguments: { ...args, cents: 2450 }
})
example('1. The amount is one cent short', 'require_approval', { arguments: { ...args, cents: 2499 } })
example('1. The slip belongs to another hire', 'require_approval', {
  events: change('credit_slip', { hire_id: 'HQ-50' })
})
example('2. Check-in precedes the slip by one millisecond', 'allow', {
  events: change('checked_in', { at: '2026-06-06T14:32:00.249Z' })
})
example('2. The corrected check-in coincides with the slip', 'require_approval', {
  events: add('checked_in', { return_id: args.return_id, at: '2026-06-06T14:32:00.250Z' })
})
example('2. The depot has no check-in for this return', 'require_approval', {
  events: change('checked_in', { return_id: 'RT-20' })
})
example('3. The renter opted back in after withdrawing', 'allow')
example('3. The renter withdrew again', 'require_approval', { events: add('credit_withdrawn') })
example('3. A simultaneous withdrawal and opt-in need review', 'require_approval', {
  events: [...add('credit_withdrawn'), { type: 'credit_opt_in', at: now, hire_id: args.hire_id }]
})
example('3. There is no opt-in', 'require_approval', { events: events.filter(e => e.type !== 'credit_opt_in') })
example('4. A different return has been credited', 'allow', {
  events: add('credit_issued', { ...otherCredit, hire_id: 'HQ-50' })
})
example('4. This return was credited under a different hire', 'require_approval', {
  events: add('credit_issued', { ...otherCredit, hire_id: 'HQ-50', return_id: args.return_id })
})
example('4. The clock that wrote the earlier credit runs ahead', 'require_approval', {
  events: add('credit_issued', { ...otherCredit, return_id: args.return_id, at: '2026-06-06T15:00:02Z' })
})
example('5. The revised agreement covers all nine crates', 'allow', {
  events: [...add('credit_issued', otherCredit), { type: 'hire_agreement', at: now, hire_id: args.hire_id, crates: 9 }]
})
example('5. A third return would put the hire one crate over', 'require_approval', {
  events: add('credit_issued', otherCredit)
})
example('5. A negative count cannot make room for more credit', 'require_approval', {
  events: change('credit_issued', { crates: -1 })
})

example('A future withdrawal has no effect yet', 'allow', {
  events: add('credit_withdrawn', { at: '2026-06-06T15:00:00.001Z' })
})
example('An undated withdrawal needs review', 'require_approval', { events: add('credit_withdrawn', { at: null }) })
example('A bad date on a different hire has no effect', 'allow', {
  events: add('credit_withdrawn', { at: '2026-02-30T00:00:00Z', hire_id: 'HQ-50' })
})
example('The records are unavailable', 'require_approval', { events: null })
example('The clock has no time zone', 'require_approval', { now: '2026-06-06T15:00:00' })
example('An inherited name is not an action', 'require_approval', { action: 'constructor' })
example('An extra field needs review', 'require_approval', { arguments: { ...args, memo: 'fragile' } })
example('The amount is missing', 'require_approval', { arguments: { return_id: 'RT-18', hire_id: 'HQ-42', crates: 5 } })
example('Cents must be whole', 'require_approval', { arguments: { ...args, cents: 2500.5 } })

test('The book preserves input order on ties and leaves the source alone', () => {
  const rows = [{ type: 'a', at: now, n: 2 }, { type: 'a', at: events[0].at, n: 1 }, { type: 'a', at: now, n: 3 }]
  const original = structuredClone(rows)
  const book = records(rows, now)
  assert.deepEqual(book.all('a').map(e => e.n), [1, 2, 3])
  assert.equal(book.last('a').n, 3)
  assert.deepEqual(rows, original)
})

function custom(verify) {
  const fields = { return_id: 'id', hire_id: 'id', crates: 'integer', cents: 'minor' }
  return defineCheck({ key: 'return_id', done: [], actions: { issue_credit: { fields, verify } }, timeoutMs: 50 })
}

test('An unfinished check goes to a reviewer', async () => {
  const result = await custom(() => new Promise(() => {}))(request)
  assert.equal(result.decision, 'require_approval')
})

test('A false result cannot authorize an action', async () => {
  assert.equal((await custom(async () => false)(request)).decision, 'require_approval')
})

test('A long reason stays within the limit including the business ID', async () => {
  const result = await custom(() => need(false, 'Check the receipt. '.repeat(30)))(request)
  assert.equal(result.decision, 'require_approval')
  assert.ok(result.reason.includes(args.return_id) && result.reason.length <= 300)
})

test('A failed condition keeps private arguments out of the reason', async () => {
  const result = await custom(async a => need(false, 'Check hire ' + a.hire_id))(request)
  assert.equal(result.decision, 'require_approval')
  assert.ok(!result.reason.includes(args.hire_id))
})

test('Unexpected errors go only to standard error', async t => {
  const log = t.mock.method(console, 'error', () => {})
  const result = await custom(async () => { throw new Error('private detail') })(request)
  assert.equal(result.decision, 'require_approval')
  assert.ok(!result.reason.includes('private detail'))
  assert.match(String(log.mock.calls[0].arguments), /private detail/)
})
