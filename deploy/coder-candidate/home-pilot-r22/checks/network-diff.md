# R22 network differences (prepare only; do not apply here)

Current facts: LAN `192.168.1.0/24`; control `.205`, t4-01 `.210`, t4-02 `.211`,
external NAS `.201`. Keep legacy `10.0.0.179/32` compatibility for old PV/NFS sources.

## Runtime -> Kubernetes API

`deploy/lab-runtime/networkpolicy.yaml` currently permits only `10.0.0.179/32:6443`.
The current control endpoint is `192.168.1.205`; the minimal change is to **add** one egress
item while retaining the legacy item:

```yaml
    - to:
        - ipBlock:
            cidr: 192.168.1.205/32
      ports:
        - protocol: TCP
          port: 6443
```

Do not replace the whole egress list, do not widen to `192.168.1.0/24`, and keep DNS/W2
internal listener entries.

## Workspace -> NAS

Do **not** add `192.168.1.201:2049` to any workspace NetworkPolicy. Users must not mount the
NAS directly or reach its NFS RPC. Longhorn data-plane pods on compute nodes use host/their
own namespace; any NAS egress belongs there, not in `coder-u-*`.

## Admission namespaces

No per-owner namespaceSelector change is needed: Runtime labels new `coder-u-*` namespaces
with `lab.example/managed-by=lab-runtime`, so the existing webhook/VAP selectors apply.
Appending owners to `--pilot-owners` must not broaden the selector or copy old owner labels.
