# Pilot candidate: official Coder (Helm)

This directory renders the official Coder chart for an **isolated candidate**
next to the running pilot. Nothing here is applied by the worker; the commands
below are for review and joint acceptance.

## Pinned artifacts (verified 2026-11-13)

| Item | Value |
| --- | --- |
| Helm repo | `https://helm.coder.com/v2` |
| Chart | `coder` `2.38.7`, appVersion `2.38.7` |
| Chart tarball | `https://helm.coder.com/v2/coder_helm_2.38.7.tgz` |
| Tarball SHA-256 | `b435592e649945438ee661cb1cf0c4d910cbca39c7d43c2d82c587f8f3dbfb94` |
| Image | `ghcr.io/coder/coder:v2.38.7` |
| Image index digest | `sha256:58a163a10ce05c0c254f2cb6fb2fe8f94d6021a8ff5a611e288ff5078141fb80` |
| linux/amd64 digest | `sha256:16d20b8bdda73cda5eb5f00d3992dc1a18f797f41422099761a798756dfdcc74` |

The chart does not run its own database; the candidate uses the external
PostgreSQL from `deploy/platform/postgres`. No Kubernetes, PostgreSQL or
Terraform provider upgrade is part of this candidate.

`chart.lock.json` is the machine-readable form and is enforced by `render.sh`
and `pin-image.py`.

## Render and review (no cluster access)

```sh
cd clusters/pilot/coder
./render.sh                                  # online: uses the helm repo
CHART_TGZ=/path/coder_helm_2.38.7.tgz ./render.sh   # offline: verifies the tarball hash first
```

`render.sh` writes `rendered.yaml` and then runs `check_render.py`, which fails
if the image is not the pinned amd64 digest, if a mutable tag remains, if the
service is not ClusterIP, if the ingress or a database StatefulSet appears, or
if the security context is not non-root/read-only.

## Prerequisites for a candidate deployment (joint acceptance)

1. Namespace `lab-coder-official` (`namespace.yaml`) and the `coder-postgres`
   Secret with a freshly generated password (`secret.example.yaml`).
2. Candidate PostgreSQL is up and the `coder` database exists
   (`deploy/platform/postgres`), with the dump restored and row counts verified.
3. The pinned image exists in the node cache or can be pulled once; confirm by
   digest, not by tag.
4. The gateway upstream is switched to `coder.lab-coder-official.svc:80`. The
   candidate keeps `CODER_ACCESS_URL=https://coder.lab.internal` and terminates
   TLS at the gateway; do not expose the Service directly.
5. `helm template` output reviewed and a **server** dry-run performed by the
   coordinator. The worker did not run either against the cluster.

## RBAC contract with W3 (rendered, not applied)

The chart renders a **namespace-scoped** `Role coder-workspace-perms` and its
`RoleBinding` in the release namespace only, covering `pods`,
`persistentvolumeclaims` and `apps/deployments` (create/delete/get/list/patch/
update/watch). It grants nothing in `coder-u-<uuid>` namespaces.

W3 must therefore create an equivalent Role/RoleBinding for the `coder` ServiceAccount
in each user namespace it creates, or provide a narrower provisioning path.
W1 does not create or widen that binding, and the worker did not apply it.

## Rollback

- Candidate only: `helm uninstall coder -n lab-coder-official` and delete the
  namespace. The database, its PV and the backups live in `lab-platform` and are
  not touched by Helm.
- If the gateway was switched: restore the previous upstream (the running pilot
  Service) and reload the gateway; the old pilot was never stopped.
- Never delete `lab-platform` PVs/PVCs, the PostgreSQL directory or the backup
  PVC to "clean up" a failed candidate.
