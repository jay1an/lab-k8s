# Legacy gateway / DNS / certificate retirement package (W1 R42)

Default is read-only/plan. Host changes need root in the control-node terminal and are performed
by the coordinator; workers do not apply them.

## Exact legacy hosts

| Legacy | New | Action |
|---|---|---|
| coder-candidate.lab.internal | coder.lab.apple1ab.site | remove legacy host from Caddy/hosts |
| idp-candidate.lab.internal | idp.lab.apple1ab.site | remove legacy host from Caddy/hosts |
| *.apps.coder-candidate.lab.internal | *.apps.lab.apple1ab.site | remove legacy wildcard |

All other Caddy sites must remain unchanged. The old candidate certificate/CA is retired only
after Caddy, Pods, templates and trust stores show no consumer.

## Inventory (root, per node)

```sh
sudo deploy/platform/legacy-gateway/inventory-readonly.py --output /root/legacy-inventory.json
```

Run on `lab-control-01`, `lab-t4-01`, `lab-t4-02`. The probe reads addresses/routes, lab units,
`/etc/hosts` marker, fstab/exports old-address hits, Caddy host/cert **paths** (never private key
contents), NFS PVs and pods referencing old hosts, and Longhorn backup targets. On a non-root
account Caddy/cert fields report `permission_or_missing`; that is expected.

## Plan (root, control)

```sh
sudo deploy/platform/legacy-gateway/legacy-gateway.py plan \
  --caddy /etc/lab-portal/caddy.json --hosts /etc/hosts
```

The plan refuses if any of the three old hosts is absent, a new host is absent, an old host is
embedded outside `host/sni` lists, or an unrelated site set changes. It removes the
`# BEGIN/END LAB-CANDIDATE-A1` hosts block and reports old certificate candidates without
deleting them.

## Apply (root, control; after W2/W3/W5 evidence)

Create an evidence JSON with all true:
`old_pods_clear, template_refs_clear, old_nfs_clear, old_backup_deps_clear, old_proxy_clear,
new_routes_verified` (plus `cert_no_consumers` for cert retirement).

```sh
sudo deploy/platform/legacy-gateway/legacy-gateway.py apply --execute \
  --evidence /root/legacy-evidence.json
```

Apply backs up the active release's `caddy.json` and `/etc/hosts` under
`/var/backups/lab-legacy-gateway/gateway-<UTC>/` (0700), stages a new release, switches
`/etc/lab-portal`, restarts `lab-portal-gateway.service`, checks the old host is no longer 200
and the new host is 200, then removes the legacy hosts block. Failure rolls back the symlink and
restarts the unit.

```sh
sudo deploy/platform/legacy-gateway/legacy-gateway.py rollback \
  --backup /var/backups/lab-legacy-gateway/gateway-<UTC>
```

Rollback switches to the recorded previous release, restores `/etc/hosts`, restarts the unit and
checks the old host returns 200.

## Certificate phase

After old hosts stop being served and W2/W3 confirm no Pod/template/trust consumer:

```sh
sudo deploy/platform/legacy-gateway/legacy-gateway.py retire-cert \
  --old-cert /etc/lab-portal/certs/<old-candidate>.pem \
  --evidence /root/legacy-evidence.json
```

It refuses unless `cert_no_consumers=true`, copies the certificate and matching `-key.pem` into
`/var/backups/lab-legacy-gateway/certs-<UTC>/` (0700, files 0600), and retains the source for the
rollback window. Private key contents are never printed. Delete only from the approved list after
the window. New certificate (`/etc/lab-portal/certs/lab-apple1ab-fullchain.pem`, expiry
2027-03-09) and its renewal path remain untouched.

## DNS responsibilities

- LAN hosts block: removed by the plan; new hosts remain.
- Cluster CoreDNS: read-only `kubectl -n kube-system get configmap coredns -o yaml` (current
  forwarding only to .205 for `lab.apple1ab.site`); do not edit here.
- Headscale/VPS split DNS: maintain existing configuration; no change in this package.
- Public DNS and the new public certificate/renewal path remain live.

## Tests

```sh
cd deploy/platform/legacy-gateway
python3 -m unittest test_legacy_gateway -v
```

Synthetic tests cover host-only removal, unrelated-site preservation, incomplete/embedded old
host refusal, and hosts marker-only removal. No real Caddy/DNS/certificate mutation was made.

## Phase order after review (R42F)

1. `plan` (old hosts still present) → stop old entry:
   `sudo legacy-gateway.py apply --execute --evidence ...`
   This removes old host/sni matches and the hosts block, keeps old TLS `load_files`.
2. Verify old `/lab/` no longer 200 and **new** `/lab/`, new OIDC discovery (`/realms/lab-candidate/.well-known/openid-configuration`) and the new applications wildcard are 200. (`apply` performs this check; logs show `old`, `new`, `new_idp`, `new_apps`.)
3. Remove the old TLS entry only after old hosts stopped:
   `sudo legacy-gateway.py remove-cert --old-cert <old.pem> --evidence ...`
   Requires `old_hosts_stopped` and `new_routes_verified`; removes exactly the whitelisted
   `load_files` entry, retains the new `lab-apple1ab` certificate and other sites' certificates,
   stages/validates/switches and verifies routes. It does not require old hosts to still exist.
4. After W2/W3 trust-consumer checks:
   `sudo legacy-gateway.py retire-cert --old-cert <old.pem> --evidence ...`
   Requires `cert_no_consumers=true`, copies cert + matching key to a restricted backup; no
   private-key output.
5. Rollback: `rollback --backup ...` recreates an atomic symlink to the recorded previous
   release, restores `/etc/hosts`, restarts the gateway and checks old `/lab/` returns 200.

Empty `host: []` / `sni: []` branches are pruned; mixed new/other host lists, listeners and
unrelated sites are unchanged. Stage runs as root and assigns the staged directory/config and
symlinks to group `lab-portal-gateway` with 0750/0640, then runs the active release's Caddy
`validate` before switching. Failure (restart, old/new check, hosts write) recreates a fresh
atomic link to the old release, restores `/etc/hosts`, restarts and verifies old `/lab/`; it never
leaves the active symlink on the failed stage.

## DNS/unit retirement notes

- Caddy source: active release `/etc/lab-portal/caddy.json` (root-only; plan run by coordinator).
- LAN DNS source: `/etc/hosts` block `# BEGIN/END LAB-CANDIDATE-A1` (removed with `apply`).
- Cluster CoreDNS: read-only `kubectl -n kube-system get configmap coredns -o yaml`; its existing
  forwarding is retained.
- Headscale/VPS split DNS and public DNS remain on the current configuration; no change here.
- Stopped legacy 179 units: `lab-nas-legacy-address.service` on control and
  `lab-nas-legacy-route.service` on compute. Inventory lists files; disable/mask/remove only after
  the joint window confirms no old route/export consumers. Do not batch-stop all `lab-*`.
- Both NAS Longhorn backup targets (`longhorn-backup`, `platform-backup/legacy-control-r34`) and
  the migrated archive remain untouched.

## Second review fixes (R42F)

- An old-exclusive match is removed with its **entire route**: host-only, host+path and old-only
  SNI connection policies disappear, including their handlers. Mixed host lists keep the new and
  unrelated branches; no `host: []`/`sni: []` remains.
- New-route verification uses the public trust store (no `-k`): new `/lab/`, new OIDC discovery
  and new application wildcard. Old Coder, old IdP and old wildcard are each checked separately
  (with the legacy CA) and must not return 200.
- Certificate phases accept only the approved pair `candidate.crt` + `candidate.key` from the
  active config's `load_files`. `remove-cert` removes exactly that pair; unrelated/shared
  certificates are refused. `retire-cert` copies **both** certificate and private key to the
  restricted backup and never prints key contents.
- Order: stop legacy hosts → remove approved `load_files` pair → verify → archive pair after
  `cert_no_consumers`. The rollback window retains the real old pair.
