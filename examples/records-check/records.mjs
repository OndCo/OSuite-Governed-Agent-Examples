class Review extends Error {}

export function need(condition, reason) {
  if (!condition) throw new Review(reason)
}

function date(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const day = new Date(value)
  return Number.isFinite(day.getTime()) && day.toISOString().startsWith(value)
}

function time(value) {
  const utc = /^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,3})?(?:Z|\+00:00)$/
  if (typeof value !== 'string' || !utc.test(value) || !date(value.slice(0, 10))) return NaN
  return Date.parse(value)
}

export function records(events, now) {
  const cutoff = time(now)
  need(Number.isFinite(cutoff), 'The check needs a valid UTC time.')
  need(Array.isArray(events), 'The records are missing or unreadable.')

  function all(type, fields = {}) {
    const pairs = Object.entries(fields)
    const matches = []
    for (const row of events) {
      if (row?.type !== type) continue
      if (!pairs.every(([k, v]) => v != null && Object.hasOwn(row, k) && row[k] === v)) continue
      const ms = time(row.at)
      need(Number.isFinite(ms), 'A matching record has a missing or invalid UTC time.')
      if (ms <= cutoff) matches.push({ ...row, ms })
    }
    return matches.sort((a, b) => a.ms - b.ms)
  }

  return { all, last: (type, fields) => all(type, fields).at(-1), now: cutoff }
}

const types = {
  id: value => typeof value === 'string' && value.trim().length > 0,
  minor: value => Number.isSafeInteger(value) && value > 0,
  integer: Number.isSafeInteger,
  date
}

function validate(args, fields, key) {
  need(args && typeof args === 'object' && !Array.isArray(args), 'The action needs a set of arguments.')
  need(Object.hasOwn(fields, key), 'The action has no business ID field.')
  need(Reflect.ownKeys(args).length === Object.keys(fields).length, 'Check for missing or extra arguments.')
  for (const [name, type] of Object.entries(fields)) {
    need(Object.hasOwn(args, name) && Object.hasOwn(types, type) && types[type](args[name]),
      'Check the value of ' + name + '.')
  }
}

const fallback = 'A reviewer needs to check the records for this action.'

export function defineCheck({ key, done, actions, timeoutMs = 2000 }) {
  return async function check(input) {
    const start = performance.now()
    let timer, prefix = '', privateValues = []
    try {
      const { action, arguments: args, events, now } = input ?? {}
      need(typeof action === 'string' && Object.hasOwn(actions, action), 'This action is not registered.')
      const { fields, verify } = actions[action]
      validate(args, fields, key)
      const id = String(args[key])
      if (id.length <= 80 && !/\p{C}/u.test(id)) prefix = 'Request ' + id + '. '
      privateValues = Object.keys(fields).filter(k => k !== key).map(k => String(args[k]))

      const book = records(events, now)
      // The clock of the system that wrote the record can be ahead, so its time does not count here.
      need(!events.some(row => done.includes(row?.type) && row[key] === args[key]),
        'This request has already been carried out.')

      const late = 'The record check ran out of time.'
      const remaining = () => timeoutMs - (performance.now() - start)
      need(remaining() > 0, late)
      const timeout = new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Review(late)), remaining())
      })
      const result = await Promise.race([verify(args, book), timeout])
      // A synchronous check can finish before the timer gets a turn.
      need(remaining() > 0, late)
      need(result === undefined || result === true, fallback)
      return { decision: 'allow', reason: prefix + 'The records support this action.' }
    } catch (error) {
      let reason = fallback
      if (error instanceof Review) {
        const message = error.message.trim()
        if (message && !privateValues.some(value => message.includes(value))) reason = message
      } else {
        console.error(error)
      }
      return { decision: 'require_approval', reason: (prefix + reason).slice(0, 300) }
    } finally {
      clearTimeout(timer)
    }
  }
}
