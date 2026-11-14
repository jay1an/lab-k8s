#!/usr/bin/env node
// Minimal fake Coder for W4's live public-API round trip. It implements only
// GET /api/v2/users/me, which is the endpoint the Lab API uses to verify a
// browser session. It is a test double for Coder, never a production service.
import http from 'node:http'

export function createFakeCoder({ port = 18100, users }) {
  const byToken = new Map(users.map((user) => [user.token, user]))
  const server = http.createServer((req, res) => {
    const url = new URL(req.url, `http://127.0.0.1:${port}`)
    if (req.method === 'GET' && url.pathname === '/api/v2/users/me') {
      const token = req.headers['coder-session-token']
      const user = token ? byToken.get(String(token)) : undefined
      if (!user) {
        res.writeHead(401, { 'Content-Type': 'application/json' })
        res.end(JSON.stringify({ message: 'invalid session' }))
        return
      }
      res.writeHead(200, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify({ id: user.id, username: user.username, status: 'active' }))
      return
    }
    res.writeHead(404, { 'Content-Type': 'application/json' })
    res.end(JSON.stringify({ message: 'not implemented by the fake Coder' }))
  })
  return new Promise((resolve) => server.listen(port, '127.0.0.1', () => resolve(server)))
}

// Standalone mode: node fake-coder.mjs
if (import.meta.url === `file://${process.argv[1]}`) {
  const port = Number(process.env.FAKE_CODER_PORT ?? 18100)
  const users = [
    {
      token: process.env.MEMBER_SESSION_TOKEN ?? 'member-session-token-w4r4',
      id: '11111111-1111-4111-8111-111111111111',
      username: 'demo-member',
    },
    {
      token: process.env.ADMIN_SESSION_TOKEN ?? 'admin-session-token-w4r4',
      id: '22222222-2222-4222-8222-222222222222',
      username: 'demo-admin',
    },
    {
      token: process.env.ADVANCED_SESSION_TOKEN ?? 'advanced-session-token-w4r4',
      id: '33333333-3333-4333-8333-333333333333',
      username: 'demo-advanced',
    },
  ]
  await createFakeCoder({ port, users })
  console.log(`fake coder on http://127.0.0.1:${port}`)
}
