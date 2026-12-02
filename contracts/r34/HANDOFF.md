# R34 W2 legacy NFS → Longhorn Home migration CLI

Product `fea4039`. No public API. One admin-run CLI on a protected host:

```bash
# DSN only from a private environment/file; never argv/log/Git.
export LAB_POLICY_DATABASE_URL='postgres://...'
go run ./cmd/lab-policy-home-migrate plan   --owner 913005cc-de2e-4ecc-a987-8dd770bcaf98
go run ./cmd/lab-policy-home-migrate begin  --owner ... --target /private/target.json
# W3 copies files and hands off canonical PVC, then:
go run ./cmd/lab-policy-home-migrate switch --owner ... --target /private/target.json
go run ./cmd/lab-policy-home-migrate status --owner ...
go run ./cmd/lab-policy-home-migrate abort  --owner ... --reason "copy failed"
```

`target.json` (private, W3-provided after PVC handoff):

```json
{"claim":"home-<uuid32>","volume":"lab-home-<uuid32>",
 "storage_class":"lab-home-longhorn","csi_driver":"driver.longhorn.io",
 "desired_bytes":107374182400}
```

States: `COPYING` → `SWITCHED` → (normal Runtime READY) / `CANCELLED`.

- `plan` read-only; checks owner/Home legacy NFS READY, no RESERVED/COMMITTED reservation,
  no PENDING/LEASED storage task; shows UID/GID/hard limit and existing migration.
- `begin` locks subject/home/account same order as admission; requires no active reservation/
  task; writes old Home snapshot+target checkpoint; Home stays NFS READY. While `COPYING`,
  admission returns `HOME_NOT_READY` so no new workspace writes the old disk; admin login/
  management/CPU reads remain.
- `switch` requires exact same target, updates Home to Longhorn claim/volume/class/CSI,
  `status=PROVISIONING`, `enforce=longhorn`, `requested_bytes=target`, preserves owner,
  UID/GID (r8 10000:10000), old hard limit/100GiB. It never marks READY; Runtime normal
  capacity/init/report must converge.
- `abort` in `COPYING` just cancels. In `SWITCHED` before the new Home is READY, restores the
  saved old NFS Home fields and state; after READY it returns 409 to avoid discarding data.
- A `CANCELLED` checkpoint can be retried with a new `begin` (old snapshot is refreshed).
- Same target/state replays are bounded: second begin/switch conflicts; repeated status/plan
  are read-only.
- Other owners/admin roles untouched. r8-member cleanup remains W3 normal interface work.
