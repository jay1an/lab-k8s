> R45 阶段的历史记录。网关和网盘均已迁至 02。当前操作查[网盘运维](README.md)。

# Nextcloud HTTPS and external-storage runbook (W1 R45, third review)

Backend: `http://192.168.1.205:8080`, Nextcloud 34.0.6.2, maintenance off. Internal DNS
`.205` answers cloud; the public/system resolver does not. Current cert SAN has only
coder/idp/*.apps, so cloud SNI currently fails (TLS alert 80).

## 1. Cloud certificate (independent, cloud-only)

- Public name: `cloud.lab.apple1ab.site`.
- Issue a **cloud-only** certificate whose SAN set is exactly `cloud.lab.apple1ab.site`; do not
  share/reuse the existing coder/idp/apps certificate and do not add those names to it.
- ACME: use DNS-01 TXT `_acme-challenge.cloud.lab.apple1ab.site` in the public zone. Do **not**
  publish a private `A` record in public authoritative DNS; keep cloud A resolution in the
  existing internal DNS / VPN split-DNS scope.
- Install as root but make it readable by the gateway service account:
  owner `root:lab-portal-gateway`, directory 0750, cert 0640, key 0640 (or equivalent ACL), **not**
  root-only 0600. The service runs `lab-portal-gateway:lab-portal-gateway`.
- Renewal must cover this independent cert and reload the gateway; the existing cert/key remain
  untouched and are not regenerated.

## 2. Gateway candidate

The target service must be exactly `listen: ["192.168.1.205:443"]`; other addresses, ports and
multiple matching services are refused. The three existing hosts must already be on that service.
The planner adds only:

```json
{"match":[{"host":["cloud.lab.apple1ab.site"]}],
 "handle":[{"handler":"reverse_proxy","upstreams":[{"dial":"192.168.1.205:8080"}]}],
 "terminal":true}
```

and one independent certificate `load_files` entry. It validates the real cert/key with OpenSSL:
regular non-symlink PEM, SAN exactly cloud, not expired, chain trusted by the system CA store,
hostname match, key pair match. `--output` writes the complete candidate for Caddy; stdout is a
redacted summary. It never writes on failure and never overwrites inputs.

```sh
sudo python3 cloud-gateway-plan.py \
  --caddy /etc/lab-portal/caddy.json \
  --cloud-cert /etc/lab-portal/certs/cloud-lab-apple1ab-fullchain.pem \
  --cloud-key  /etc/lab-portal/certs/cloud-lab-apple1ab-key.pem \
  --output /root/r45-caddy-cloud.json
sudo <active-release>/caddy validate --config /root/r45-caddy-cloud.json
```

For an isolated test only, pass `--ca-file <test-ca>`; production must use system trust. Never use
a hand-entered SAN or a self-signed cert as production evidence.

## 3. Staged switch / rollback

1. Back up the active release `caddy.json`; stage the candidate in a new release directory with
   `root:lab-portal-gateway` 0750/0640, symlink non-caddy files.
2. Validate the staged config; switch `/etc/lab-portal`; restart `lab-portal-gateway`.
3. Verify `https://cloud.lab.apple1ab.site/status.php` 200, `/login` and `/apps/dashboard/`,
   WebDAV `/remote.php/dav/files/<user>/` 207; keep coder `/lab/` 200, IdP discovery 200, app
   wildcard 400.
4. Rollback: switch back to the saved release, restore previous cert/config if changed, restart;
   remove only the cloud route/cert entry.

## 4. Proxy source and direct HTTP

Determine the actual Nextcloud-visible proxy source (root):

```sh
sudo -u www-data php occ config:system:get trusted_proxies
sudo -u www-data php occ config:system:get forwarded_for_headers
sudo -u www-data php occ config:system:get overwriteprotocol
sudo -u www-data php occ config:system:get overwritehost
sudo -u www-data php occ config:system:get overwrite.cli.url
# Caddy/upstream access log for the cloud request
sudo journalctl -u lab-portal-gateway --since -10min | tail -50
```

Add only the observed proxy source to `trusted_proxies`; do not add a private range. Prefer
trusted-proxy header recognition over a global `overwritehost`/`overwriteprotocol`. Verify both:

```sh
curl http://192.168.1.205:8080/status.php   # direct backend 200
curl https://cloud.lab.apple1ab.site/status.php  # proxied 200, no redirect loop
```

`trusted_domains` may add cloud while preserving all existing entries. The loopback proxy source
seen in isolated tests is not evidence for the live trusted_proxies list.

## 5. Isolated external storage (same NAS, two approved dirs)

Only `/nas/datasets` and `/nas/models` are exported; backup/archive/personal Home are never
mounted. Host mounts:

- read-only public: `/srv/nextcloud/ro/datasets`, `/srv/nextcloud/ro/models`
- curator write: `/srv/nextcloud/curator/datasets` (models only if approved), separate mount

For the installed `files_external` version, create with the applicable group already limited
(no period where everybody can see it), then set readonly for public mounts. **Use actual group
IDs from W2, not display names.** Public entry is made read-only at the mount layer first.

```sh
sudo -u www-data php occ files_external:list
sudo -u www-data php occ files_external:create "Public datasets" local null::null \
  --config datadir=/srv/nextcloud/ro/datasets --applicable-group=<students-gid>
sudo -u www-data php occ files_external:option <id> readonly true
sudo -u www-data php occ files_external:applicable --add-group <group-id> <id>
# curator: separate storage, curator group only, writable
sudo -u www-data php occ files_external:create "Curator datasets" local null::null \
  --config datadir=/srv/nextcloud/curator/datasets --applicable-group=<curator-gid>
sudo -u www-data php occ files:scan --path="/<user>/files/Public datasets"
```

Verify with a fresh test file in an isolated test subdirectory: public user read 200/write 403,
curator write succeeds, read-back identical; web and Coder `/datasets` `/models` read-only view;
backup/archive/Home absent from browser and WebDAV listing. Remove the test file/storage/group and
host mounts afterward. Do not touch real datasets/models.

## 6. Test commands

```sh
cd deploy/platform/nextcloud
python3 -m unittest test_cloud_gateway -v
CADDY="$HOME/.cache/coder-notebooks-edge.DnHrznwN/caddy" \
  python3 /home/jay1an/coder/development/scripts/review/r45/gateway.py ./cloud-gateway-plan.py
```

The central gateway probe must show target/output PASS and overlap, untrusted, other_address,
other_port all rejected with no output; the local tests cover full candidate/existing preservation,
expired/SAN/key negatives.

## Isolated execution evidence (fourth review)

A temporary Nextcloud 34.0.6.2 (SQLite, PHP 8.3, loopback only) was installed from the central
`prep.sh` cache. Three local `files_external` mounts were created with the installed OCC syntax:

```text
Public datasets  local  datadir=<tmp>/public/datasets  --applicable-group=lab-students  readonly=true  (id 1)
Public models    local  datadir=<tmp>/public/models    --applicable-group=lab-students  readonly=true  (id 2)
Curator datasets local  datadir=<tmp>/curator/datasets --applicable-group=lab-curators readonly=false (id 3)
```

DAV results (loopback, temporary local users/groups): student public datasets/models read 200,
public writes 403; curator write 201 and read-back byte-identical; student+curator reads public
200 and writes curator 201; scoped `files:scan` refresh read 200; backup/archive paths 404.
The temporary files, users, DB and HTTP server were removed. Evidence:
`evidence-r45-isolated.json`.

These local group names are not production GIDs; W2 must provide the real group IDs before the
NAS mounts are applied. Public mounts must be made read-only at the mount layer before creating
the Nextcloud entry to avoid a write window.
