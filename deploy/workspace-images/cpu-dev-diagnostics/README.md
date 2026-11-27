# CPU diagnostics environment (R26)

Built from the accepted local `lab.local/cpu-dev:r15k` (not the online VSCode base
`8b4e536d…`). Adds Debian 13 packages at build time: `iproute2`, `iputils-ping`,
`dnsutils`, `ca-certificates`.

- Image: `lab.local/cpu-dev-diag:r26`
- Image ID: `sha256:3b6ad56f61622f525956fca495f91553713322ddc97be92ff2abf0359c3cfd07`
- OCI archive: `/home/jay1an/coder/target-r26/cpu-dev-diag.oci.tar` (1.7GB)
- archive sha256: `44897f3e63736d97c4fb0c1fc8f0ab69d6f063e2ca32c4c31cf9e982dc0b7574`
- Build: `buildah bud --network host --layers -t lab.local/cpu-dev-diag:r26 .`
- Reproduce from the accepted base only; no large downloads.

Contents (base accepted versions): Python 3.13.5, git/curl/CA, code-server 4.145.2,
JupyterLab 4.6.6, Node 24.22.3, Codex 0.170.0, Claude 2.1.327, dsh 0.2.2-rc.1, plus
`ip`/`ss` (iproute2), `ping` (iputils-ping), `dig` (dnsutils). Non-root USER 1000; tools under
`/opt/lab-tools` (immutable); Home holds venv/config; agent auto-update disabled.

## UID 31011/31012 smoke

`ip -br addr`, `ss -ltn`, Python/VSCode/Jupyter and the three agents run. Loopback `ping`
fails in the rootless smoke: host `net.ipv4.ping_group_range = 1 0` excludes these UIDs and
buildah drops the ping file capability (`cap_net_raw=ep` not effective). Minimal conditions are
either (a) set `net.ipv4.ping_group_range` to include the workspace GIDs (host sysctl, joint
approval), or (b) grant CAP_NET_RAW (not proposed). No privileged/NET_ADMIN/root-writable
system was added. External ping/DNS remains a joint field check.

Read-only root is a runtime setting; `buildah run` does not enforce it. Use
`readOnlyRootFilesystem: true` + writable Home/tmp in the template.

## Persistence / security

System packages are image-layer only; user venv/config lives in Home; `/opt/lab-tools` stays
read-only; no accounts/tokens baked in; existing per-workspace Codex state isolation and
disabled auto-update remain.
