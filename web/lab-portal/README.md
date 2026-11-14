# Lab Portal (W4)

Independent web portal for the Coder pilot. It renders Lab identity, quota, resource
requests, approvals and storage status. It does **not** reimplement Coder: workspaces,
Web Terminal, `coder ssh`, VS Code and JupyterLab stay in the official Coder UI, and the
portal only links to them.

The only API this client may call is the coordinator-frozen public contract
`contracts/portal-public.v1.1.openapi.yaml` (v1.1.0), served same-origin under
`/api/v2/lab/platform`.

## Status

- UI, typed API adapter, fixture preview, tests and a production build are delivered.
- **Live API round trip executed** in round 4 against the producer at
  `coordination-round4-v1` (128e814): real `lab-policy` binary, isolated PostgreSQL and a
  fake Coder session verifier. 9 adapter tests cover `/me`, submit, duplicate submit,
  independent-admin approval, member-visible grant/decision, withdraw refusal, revoke,
  self-approval rejection and an All-Pool Member staying non-admin.
  See `docs/reports/W4-R4.md`. This is a loopback verification, not a deployment or a
  full workspace-launch acceptance.
- Fixture mode is opt-in and permanently labelled. The live adapter never falls back to
  fixture data: API errors render an error state instead.
- Preview mode and persona are remembered for the browsing session, so preview
  navigation and refresh keep the selected demo state.

## Commands

Requires Node.js ≥ 22.12 (verified with v22.20.0, Linux amd64).

```bash
npm ci                 # install exactly the lockfile
npm run dev            # http://127.0.0.1:5173/lab/?mode=fixture&persona=basic
npm run build          # contract check, fixture check, typecheck, vite build -> dist/
npm run preview        # http://127.0.0.1:4173/lab/?mode=fixture&persona=basic
npm test               # vitest (jsdom)
npm run check          # everything above plus tests and build
npm run codegen        # regenerate src/api/schema.d.ts from the frozen contract
npm run check:contract # hash + regeneration check against the frozen contract
npm run check:fixtures # structural validation of the coordinator fixtures
npm run live:stack     # loopback fake Coder + real lab-policy + portal proxy (see integration/)
npm run test:live      # skipped unless LAB_PORTAL_LIVE_* is set
```

`npm run build` fails if `contracts/portal-public.v1.1.openapi.yaml` no longer matches
`src/api/contract.sha256`, or if the generated TypeScript schema is stale. The contract is
frozen in this round: do not edit it here.

## Run modes

| Mode | How to select | Data | Notes |
| --- | --- | --- | --- |
| `live` | default in a normal build | real `/api/v2/lab/platform` | Cookie auth, CSRF from `GET /me` |
| `fixture` | `?mode=fixture` or `VITE_PORTAL_MODE=fixture` at build time | `src/fixtures/me/*.json` plus synthetic requests/grants/users/audit | Always shows the preview banner; mutations are in-memory only |

Personas for the fixture mode: `?persona=basic|gpu|advanced|admin|onboarding`.

`?mode=live` always wins over a build-time fixture default, so a live build can be
verified without rebuilding.

Scratch is disabled by default in the UI even when the policy service records an
allowance, because the pilot has no Scratch supply chain. Set `VITE_SCRATCH_SUPPLY=enabled`
only when a deployment actually attaches Scratch disks; the Storage page still discloses
the recorded allowance and that it is unusable.

## Live integration requirements (coordinator / gateway)

The portal is a static SPA mounted at `/lab/` on the same site as Coder:

1. Serve `dist/` at `/lab/` and rewrite unknown `/lab/*` paths to `/lab/index.html`
   (client-side routing).
2. Route `/api/v2/lab/platform/*` to the public Lab API listener (the contract's
   `servers[0].url`), preserving `/lab/` as the portal base. No CORS: same origin.
3. The browser needs the Coder session cookie on that origin (`coder_session_token`,
   HttpOnly). The portal never reads it. `GET /me` returns the Lab CSRF token; writes send
   `X-Lab-CSRF`. The backend must also verify the same-origin `Origin` header.
4. Set `VITE_PORTAL_MODE=live` (the default) for the deployed artifact; do not ship a
   fixture-defaulted build.
5. Cache hashing: `dist/assets/*` are content-hashed; `index.html` must be served
   `no-cache` so a new build is picked up after a refresh.

Not provided here (out of W4 scope): gateway config, TLS, DNS, Deployment manifests.

## Design notes

- **Null is not zero.** `Budget`/`Usage` fields may be `null`; the UI renders
  `Not configured` (limits) or `Unavailable` (usage) and never substitutes 0.
- **Capability ≠ capacity.** Pool `open`/`requires_approval_for` describe platform policy;
  the UI says explicitly that this is not physical free capacity.
- **Premium is closed.** The page shows the backend `closed_reason` and disables requests.
- **Approval ≠ reservation.** The UI repeats this at every approve/launch affordance.
- **Grant expiry.** The copy states that automatic forced stop is off by default; expiry
  blocks new launches and records a pending reclaim.
- **Scratch.** Not enabled by this pilot's supply chain; shown as a delivery gap, not as a
  zero quota.
- **Permissions.** Admin navigation is convenience only; every admin page still renders
  server errors. `advanced` never implies Platform Admin, and a 403 page is shown if a
  non-admin opens `/admin/*`.
- **Idempotency.** Forms disable the submit button while in flight; the authoritative
  guarantee is the `Idempotency-Key` plus the server's transaction, and a 409 replay is
  surfaced as the existing request.
- **No secrets in the browser.** No admin token is stored; no Coder session value is read.

## Layout

```
src/
  api/        generated schema, DTO aliases, live client, fixture adapter
  components/ shell, quota, home, pools, tables, shared UI
  pages/      overview, requests (+ new/detail), grants, storage, admin/*
  portal/     session provider (loads /me, binds the CSRF token)
  tests/      adapter, fixtures, formatting and rendering tests
  fixtures/   copied coordinator `/me` examples (synthetic)
scripts/      contract hash/regeneration check, fixture validator
screenshots/  fixture preview and live-API captures (see docs/reports/W4-R4.md)
integration/  fake Coder, same-origin proxy, live stack and CDP capture tooling
```

## Screenshots

`screenshots/` holds two sets, both regenerated with `integration/capture.cjs` over CDP
(real 390px viewport and click-driven dialogs):

- `01`–`13`: fixture preview with the amber banner.
- `14`–`21`: live API through the loopback proxy, real PostgreSQL-backed data.

## Limitations

- Live verification uses a fake Coder verifier and does not launch workspaces; cluster
  admission, storage supply and workspace creation remain out of scope for W4.
- Known producer gaps from the round-four tag are listed in `docs/reports/W4-R4.md`
  (Home task row missing, duplicate-submit status differs from the contract text).
- No pagination controls beyond "limit 100" (cursors are typed but not yet used).
- No i18n; the UI is English by requirement.
- The build is a static bundle; caching/compression headers are the gateway's job.
