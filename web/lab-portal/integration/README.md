# Live verification tooling (loopback only)

These scripts let W4 run the real `LiveApi` adapter against the real Lab API
built from the same ref, without touching the cluster, the gateway, Coder or
the system database.

They are development tools, not deployment artifacts.

## What runs

| Component | Port | Purpose |
| --- | --- | --- |
| Fake Coder | 18100 | Implements only `GET /api/v2/users/me` to verify a session token |
| `lab-policy` | 18099 public, 18101 internal | Real public API from `services/lab-policy` |
| Portal proxy | 4180 | Serves `dist/` at `/lab/` and proxies `/api/v2/lab/platform` |

The fake Coder is a test double: it does not create workspaces. That is enough
for `/me`, requests, approvals, grants, Home status and audit. Workspace launch
is deliberately out of scope here.

## Prerequisites

1. Node 22 and `npm ci` in `web/lab-portal`.
2. `npm run build` (the proxy serves `dist/`).
3. An isolated PostgreSQL database and the lab-policy binary:

```sh
cd /home/jay1an/coder/worktrees/w4-round4/web/lab-portal
export PATH=/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin:$PATH
export PATH=/home/jay1an/coder/tools/go/bin:$PATH

PG_BIN=/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin \
  sh ../../services/lab-policy/scripts/dev-postgres.sh start

(cd ../../services/lab-policy && go build -o /tmp/w4r4-lab-policy ./cmd/lab-policy)
```

## Run

```sh
LAB_POLICY_DATABASE_URL='postgres://labpolicy@127.0.0.1:55432/labpolicy_w4r4?sslmode=disable' \
LAB_POLICY_BIN=/tmp/w4r4-lab-policy \
npm run live:stack
```

Open `http://127.0.0.1:4180/lab/?token=member` or `?token=admin`. The proxy sets
the official `coder_session_token` cookie and redirects; the page then runs in
live mode with real API data.

## Adapter round trip

With the stack running:

```sh
LAB_PORTAL_LIVE_BASE=http://127.0.0.1:18099/api/v2/lab/platform \
LAB_PORTAL_LIVE_MEMBER_TOKEN=member-session-token-w4r4 \
LAB_PORTAL_LIVE_ADMIN_TOKEN=admin-session-token-w4r4 \
LAB_PORTAL_LIVE_ADVANCED_TOKEN=advanced-session-token-w4r4 \
npx vitest run src/tests/live-api.integration.test.ts
```

The test is skipped by default so the normal suite stays hermetic.
