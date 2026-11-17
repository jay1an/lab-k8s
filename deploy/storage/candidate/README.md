# Candidate storage install (control node)

Inputs (real, from the public operator fixture):
`/data` ext4 `prjquota` on `/dev/sda1`, UUID `885c6f80-ad07-4926-a066-46a997e380d8`;
policy internal `172.21.140.132:8100` (HTTP, cluster-internal).

## 1. Read-only probe (safe as the invoking user)

```sh
python3 deploy/storage/candidate/probe-metadata.py
```

Prints filesystem/prjquota/capacity, storage-root and `.control/registry.json`
uid/project/quota metadata, quota-helper ELF/executable state and internal TCP
reachability. It never reads user files, password hashes or private keys.

## 2. Install plan, then execute as root

```sh
sh deploy/storage/candidate/install.sh --source <checkout> \
  --helper <verified quota-helper> [--ref <name>]
# layout-only rehearsal into a private dir:
sh deploy/storage/candidate/install.sh --source <checkout> \
  --helper <verified quota-helper> --dest /tmp/lab-storage-layout --execute --no-units
# inspect, then in the joint window:
sh deploy/storage/candidate/install.sh ... --execute
```

Layout: `/opt/lab-storage/releases/<ref>/` + `/opt/lab-storage/releases/current` symlink;
config `/etc/lab-storage/executor.json` (0600, installed only if absent);
units `lab-storage-executor`, `lab-storage-internal-tunnel`,
`lab-storage-runner`. The tunnel maps loopback `127.0.0.1:18100` to the Policy
internal HTTP service; runner only uses that loopback endpoint. No public
exposure, no TLS downgrade.

## 3. Secrets and start (root, joint)

```sh
install -m 0600 <kubeconfig> /etc/lab-storage/kubeconfig
install -m 0600 <executor-token> /etc/lab-storage/token
install -m 0600 <service-token> /etc/lab-storage/runner-token
systemctl enable --now lab-storage-internal-tunnel lab-storage-executor lab-storage-runner
```

`RestrictAddressFamilies` includes `AF_INET/AF_INET6` so kubectl can reach the
TCP API; only the executor's own listener is a Unix socket.

## 4. Preflight real UUIDs (global --config comes before the subcommand)

```sh
/opt/lab-storage/releases/current/lab-storagectl --config /etc/lab-storage/executor.json \
  preflight --user-id <full UUID> --user-id <full UUID>
```

READY requires namespace owner match, bound claim, matching Retain PV, and a
non-zero claim capacity. Public volumes are disabled (`applyPublicClaims=false`).

## 5. Stop / rollback (keep data)

```sh
systemctl disable --now lab-storage-runner lab-storage-executor lab-storage-internal-tunnel
# keep /data/lab-storage-platform, /var/lib/lab-storage, /etc/lab-storage,
# all Home directories, PV/PVC and registry; remove only the new release symlink
# after the joint window if desired.
```

Real hard-quota validation, namespace apply and the 100 GiB task remain joint;
UID/project are filled only from the probe's registry output, never guessed.
