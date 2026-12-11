# Workspace egress pilot: one CPU workspace, public HTTPS 443

This is a standalone, removable NetworkPolicy for `blush-mollusk-13`
(workspace `bed3deb4-e618-4b2b-86f4-5e4022e4d9aa`, owner
`0a985f29-705f-46bb-bf6d-caf0e8915d62`, namespace
`coder-u-0a985f29-705f-46bb-bf6d-caf0e8915d62`).

It selects only Pods carrying all four labels:

```text
app=coder-workspace
lab.example/managed-by=lab-runtime
lab.example/workspace-id=bed3deb4-e618-4b2b-86f4-5e4022e4d9aa
lab.example/owner-id=0a985f29-705f-46bb-bf6d-caf0e8915d62
```

It adds one Egress policy type and one public IPv4 TCP/443 rule. Existing
default-deny and `lab-runtime-workspace` policies remain additive, so cluster
DNS, Coder, Home and same-account access are unchanged. It has no Ingress
rules. The object name is unique and it carries no Runtime `managed-by` label,
so Runtime does not adopt or prune it; remove it with the same file.

## Render / check

```sh
python3 render_egress.py \
  --owner-id 0a985f29-705f-46bb-bf6d-caf0e8915d62 \
  --workspace-id bed3deb4-e618-4b2b-86f4-5e4022e4d9aa \
  --namespace coder-u-0a985f29-705f-46bb-bf6d-caf0e8915d62 \
  --write candidate.json

python3 test_render_egress.py
kubectl apply --dry-run=server -f candidate.json
kubectl get pod -n coder-u-0a985f29-705f-46bb-bf6d-caf0e8915d62 \
  -l lab.example/workspace-id=bed3deb4-e618-4b2b-86f4-5e4022e4d9aa \
  -o custom-columns=NAME:.metadata.name,OWNER:.metadata.labels.lab\.example/owner-id,WS:.metadata.labels.lab\.example/workspace-id
```

The renderer refuses an empty/non-UUID owner/workspace, a namespace not equal to
`coder-u-<owner>`, a different workspace, or an exclusion that leaves no public
destination.

## Apply / remove (coordinator terminal)

```sh
kubectl apply -f candidate.json
# verify the new policy is the only added object
kubectl get networkpolicy -n coder-u-0a985f29-705f-46bb-bf6d-caf0e8915d62 \
  lab-egress-pilot-bed3deb4 -o yaml
# rollback: removes only this object
kubectl delete -f candidate.json --ignore-not-found
```

IPv6 remains isolated by the existing default-deny and is not included in this
IPv4 `ipBlock`. Public DNS resolution and HTTPS are separate checks; the
policy does not by itself prove Calico/NAT/firewall egress. Private, pod/service,
Tailscale, link-local, metadata and management ranges are excluded from the
allow block.

## Pending live decisions

- Confirm actual namespace and Pod labels before applying.
- Confirm Calico/NAT and upstream firewall permit public 443.
- Confirm no IPv6 public egress is accidentally enabled; existing default-deny
  remains in force.
- The rule allows every public IPv4 HTTPS destination; a later iteration may
  narrow it to Git/npm/model endpoints after endpoint acceptance.

## R43 two test Pods (CPU + GPU)

`render_pair.py` renders a Kubernetes `List` with two independent policies, one
for the CPU test workspace and one for the GPU test workspace. Each selector is
the exact owner/workspace/managed-Pod tuple; there is no shared wildcard.

```sh
python3 render_pair.py \
  --cpu-owner "$CPU_OWNER" --cpu-workspace "$CPU_WORKSPACE" \
  --gpu-owner "$GPU_OWNER" --gpu-workspace "$GPU_WORKSPACE" \
  --write /tmp/r43-pair.json
python3 test_render_pair.py
kubectl apply --dry-run=server -f /tmp/r43-pair.json
kubectl apply -f /tmp/r43-pair.json
kubectl delete -f /tmp/r43-pair.json --ignore-not-found
```

The two targets must differ; invalid/empty UUIDs and `0.0.0.0/0` exclusions are
rejected. Apply only in the authorized window; rollback deletes exactly the
rendered List. The old single-workspace pilot policy must remain removed.
