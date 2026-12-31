import { createHmac, timingSafeEqual } from 'node:crypto'
import { createServer as httpServer } from 'node:http'
import { pathToFileURL } from 'node:url'

const maxBytes = 256 * 1024
const review = { decision: 'require_approval', reason: 'Check the request and its records before proceeding.' }

function signed(headers, body, secret, now) {
  const stamp = headers['x-osuite-timestamp']
  if (!/^\d{13}$/.test(stamp) || !Number.isFinite(now)) return false
  if (Math.abs(now - Number(stamp)) >= 300_000) return false
  const expected = createHmac('sha256', secret).update(stamp + '.').update(body).digest()
  const signatures = headers['x-osuite-signature'] ?? ''
  return signatures.split(',').some(part => {
    const match = /^v1=([\da-fA-F]{64})$/.exec(part.trim())
    return match && timingSafeEqual(expected, Buffer.from(match[1], 'hex'))
  })
}

export function createServer({ check, readRecords, secret, now = Date.now }) {
  if (typeof secret !== 'string' || secret.trim().length < 32) {
    throw new Error('Set a shared signing secret of at least 32 characters.')
  }
  return httpServer(async (req, res) => {
    if (req.method !== 'POST') return res.writeHead(405, { Allow: 'POST' }).end()
    const reply = result => res.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify(result))
    const chunks = []
    let size = 0
    try {
      for await (const chunk of req.iterator({ destroyOnReturn: false })) {
        size += chunk.length
        if (size > maxBytes) {
          req.resume()
          return res.writeHead(413, { Connection: 'close' }).end()
        }
        chunks.push(chunk)
      }
    } catch {
      return res.writeHead(400).end()
    }

    const body = Buffer.concat(chunks)
    const time = now()
    if (!signed(req.headers, body, secret, time)) return res.writeHead(401).end()

    let payload
    try {
      payload = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(body))
    } catch {
      return reply(review)
    }
    if (payload?.event !== 'guard.evaluation' || !payload.context) return reply(review)
    const { action_type: action, arguments: args } = payload.context
    try {
      const events = await readRecords()
      return reply(await check({ action, arguments: args, events, now: new Date(time).toISOString() }))
    } catch (error) {
      console.error(error)
      return reply(review)
    }
  })
}

if (import.meta.main) {
  const { check, readRecords } = await import(pathToFileURL(process.argv[2]))
  const secret = process.env.OSUITE_CHECK_SECRET
  createServer({ check, readRecords, secret }).listen(Number(process.env.PORT ?? 3000))
}
