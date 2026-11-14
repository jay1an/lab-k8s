#!/usr/bin/env node
// Loopback development stack for W4 live verification:
//   fake Coder (session verification double)
//   Lab API (the real lab-policy binary built from this ref)
//   same-origin portal proxy serving dist/ and /api/v2/lab/platform
//
// Requires an isolated PostgreSQL database and a built lab-policy binary:
//
//   LAB_POLICY_DATABASE_URL=postgres://labpolicy@127.0.0.1:55432/labpolicy_w4r4?sslmode=disable \
//   LAB_POLICY_BIN=/tmp/w4r4-lab-policy npm run live:stack
//
// This never touches the cluster, the system gateway or the real Coder.
import { spawn } from 'node:child_process'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const env = process.env

const dsn = env.LAB_POLICY_DATABASE_URL
const bin = env.LAB_POLICY_BIN
if (!dsn) throw new Error('LAB_POLICY_DATABASE_URL is required')
if (!bin) throw new Error('LAB_POLICY_BIN must point at a built lab-policy binary')

const ports = {
  fakeCoder: Number(env.FAKE_CODER_PORT ?? 18100),
  public: Number(env.LAB_POLICY_PUBLIC_PORT ?? 18099),
  internal: Number(env.LAB_POLICY_INTERNAL_PORT ?? 18101),
  proxy: Number(env.PORTAL_PORT ?? 4180),
}

const member = {
  token: env.MEMBER_SESSION_TOKEN ?? 'member-session-token-w4r4',
  id: '11111111-1111-4111-8111-111111111111',
  username: 'demo-member',
}
const admin = {
  token: env.ADMIN_SESSION_TOKEN ?? 'admin-session-token-w4r4',
  id: '22222222-2222-4222-8222-222222222222',
  username: 'demo-admin',
}
const advanced = {
  token: env.ADVANCED_SESSION_TOKEN ?? 'advanced-session-token-w4r4',
  id: '33333333-3333-4333-8333-333333333333',
  username: 'demo-advanced',
}

const children = []
function start(name, command, args, childEnv) {
  const child = spawn(command, args, { cwd: root, env: { ...env, ...childEnv }, stdio: ['ignore', 'pipe', 'pipe'] })
  const prefix = `[${name}] `
  child.stdout.on('data', (chunk) => process.stdout.write(prefix + chunk))
  child.stderr.on('data', (chunk) => process.stderr.write(prefix + chunk))
  child.on('exit', (code) => console.log(`${prefix}exited ${code}`))
  children.push(child)
  return child
}

start('fake-coder', process.execPath, ['integration/fake-coder.mjs'], {
  FAKE_CODER_PORT: String(ports.fakeCoder),
  MEMBER_SESSION_TOKEN: member.token,
  ADMIN_SESSION_TOKEN: admin.token,
  ADVANCED_SESSION_TOKEN: advanced.token,
})

start('lab-policy', bin, [], {
  LAB_POLICY_DATABASE_URL: dsn,
  LAB_POLICY_CODER_URL: `http://127.0.0.1:${ports.fakeCoder}`,
  LAB_POLICY_CODER_TOKEN: env.LAB_POLICY_CODER_TOKEN ?? 'w4r4-service-account-token-0001',
  LAB_POLICY_SERVICE_TOKENS:
    env.LAB_POLICY_SERVICE_TOKENS ??
    'runtime:w4r4-runtime-token-0000000001,storage:w4r4-storage-token-00000001,provisioner:w4r4-provisioner-token-0001',
  LAB_POLICY_CSRF_KEY: env.LAB_POLICY_CSRF_KEY ?? 'w4r4-development-csrf-key-0123456789',
  LAB_POLICY_ALLOWED_ORIGINS: env.LAB_POLICY_ALLOWED_ORIGINS ?? `http://127.0.0.1:${ports.proxy}`,
  LAB_POLICY_PUBLIC_LISTEN: `127.0.0.1:${ports.public}`,
  LAB_POLICY_INTERNAL_LISTEN: `127.0.0.1:${ports.internal}`,
  LAB_POLICY_BOOTSTRAP_ADMIN: env.LAB_POLICY_BOOTSTRAP_ADMIN ?? admin.id,
})

const proxy = start('portal-proxy', process.execPath, ['integration/portal-proxy.mjs', '--port', String(ports.proxy), '--dist', 'dist'], {
  LAB_API_URL: `http://127.0.0.1:${ports.public}`,
  MEMBER_SESSION_TOKEN: member.token,
  ADMIN_SESSION_TOKEN: admin.token,
  ADVANCED_SESSION_TOKEN: advanced.token,
})

console.log(`
Lab Portal live stack
  portal   http://127.0.0.1:${ports.proxy}/lab/?token=member
  admin    http://127.0.0.1:${ports.proxy}/lab/?token=admin
  api      http://127.0.0.1:${ports.public}/api/v2/lab/platform/meta
  member session token: ${member.token}
  admin  session token: ${admin.token}
  advanced session token: ${advanced.token}
`)

function shutdown() {
  for (const child of children) child.kill('SIGTERM')
  setTimeout(() => process.exit(0), 300)
}
process.on('SIGINT', shutdown)
process.on('SIGTERM', shutdown)
void proxy
