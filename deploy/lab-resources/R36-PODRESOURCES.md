# R36 PodResources GPU assignment (W1, no hostPath)

The non-root collector connects to `/var/lib/kubelet/pod-resources/kubelet.sock` through
an administrator-provisioned, node-pinned local PV mounted read-only. Each PV is reserved for
its telemetry PVC. The telemetry namespace keeps PSA baseline.

## Current collector logic

- PodResources has no Pod UID: collector looks up the current Pod by namespace/name, requires
  its UID, nodeName, phase and container name, then binds that UID to the device.
- A Pod created after the hardware sample stays `unknown` until a later sample verifies its
  identity. Release with a complete current sample becomes `unallocated`. Unknown identity,
  duplicate assignments and failed or stale reads remain `unknown`.
- `gpu_pods`/quota accounting is untouched.

## Topology audit (Pod → PVC → PV → node)

Expected, one per compute node:

| Deployment | nodeSelector | PVC | PV | local.path | PV nodeAffinity |
|---|---|---|---|---|---|
| gpu-collector-lab-t4-01 | kubernetes.io/hostname=lab-t4-01 | gpu-podresources-t4-01 | gpu-podresources-t4-01 | /var/lib/kubelet/pod-resources | lab-t4-01 |
| gpu-collector-lab-t4-02 | kubernetes.io/hostname=lab-t4-02 | gpu-podresources-t4-02 | gpu-podresources-t4-02 | /var/lib/kubelet/pod-resources | lab-t4-02 |

```sh
kubectl -n lab-gpu-telemetry get deploy gpu-collector-lab-t4-01 \
  -o jsonpath='{.spec.template.spec.nodeSelector}{" "}{.spec.template.spec.volumes[?(@.name=="pod-resources")].persistentVolumeClaim.claimName}{"\n"}'
kubectl -n lab-gpu-telemetry get pvc gpu-podresources-t4-01 -o jsonpath='{.spec.volumeName}{" "}{.status.phase}{"\n"}'
kubectl get pv gpu-podresources-t4-01 -o jsonpath='{.spec.local.path}{" "}{.spec.nodeAffinity}{"\n"}'
# Repeat for -02.
```

## Operator cutover

1. Render the candidate with the built image and confirm availability on both compute nodes.
   Capture the current DaemonSet manifest for rollback. Validate the candidate Pod specs with
   server dry-run and check the PVC/PV/node chain above.
2. Apply the PVs, PVCs and Pod lookup permissions. Switch one node at a time. Use a hostname
   selector to move the old DaemonSet off that node, then wait for its Pod to terminate before
   starting the replacement. The R36 rollout leaves the old DaemonSet paused with a selector
   that matches no node.
3. Verify both PVCs bind, each node has one collector, and a fresh ConfigMap sample includes a
   successful PodResources reading. Check the reported assignment against a real device allocation
   during joint acceptance.
4. If the socket cannot be reached, scale both candidate Deployments to zero and wait for their
   Pods to terminate. Restore the previous DaemonSet selector or manifest. The socket-free collector
   still reports GPU identity, memory and utilization. The administrator can retain the candidate
   claims for retry.
