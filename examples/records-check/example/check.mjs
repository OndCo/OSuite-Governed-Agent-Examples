import { readFile } from 'node:fs/promises'
import { defineCheck, need } from '../records.mjs'

export async function readRecords() {
  return JSON.parse(await readFile(new URL('./records.json', import.meta.url), 'utf8'))
}

const fields = { return_id: 'id', hire_id: 'id', crates: 'integer', cents: 'minor' }
const positiveCount = n => Number.isSafeInteger(n) && n > 0

function verify({ return_id, hire_id, crates, cents }, { all, last }) {
  const hire = { hire_id }
  const item = { hire_id, return_id }
  const slip = last('credit_slip', item)
  need(slip?.cents === cents && slip.crates === crates && crates > 0,
    'Check the amount and crate count against the latest credit slip.')

  const receipt = last('checked_in', item)
  need(receipt?.ms < slip.ms, 'The depot must check in the return before the credit slip is written.')

  const consent = last('credit_opt_in', hire)
  const withdrawal = last('credit_withdrawn', hire)
  need(consent && (!withdrawal || consent.ms > withdrawal.ms),
    'Confirm that the renter still wants store credit for this hire.')

  const limit = last('hire_agreement', hire)?.crates
  need(positiveCount(limit), 'Check the crate count on the hire agreement.')
  let total = crates
  for (const credit of all('credit_issued', hire)) {
    need(positiveCount(credit.crates), 'Check the crate count on an earlier credit.')
    total += credit.crates
  }
  need(total <= limit, 'The credits would cover more crates than the renter hired.')
}

export const check = defineCheck({
  key: 'return_id',
  done: ['credit_issued'],
  actions: { issue_credit: { fields, verify } }
})
