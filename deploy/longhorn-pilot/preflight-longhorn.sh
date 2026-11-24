#!/bin/sh
# Read-only preflight for the Longhorn pilot; does not install or create Pods.
set -eu
echo "== nodes/images =="
kubectl get nodes -o wide
kubectl get nodes -l lab.example/role=compute -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.metadata.labels.node\.longhorn\.io/create-default-disk}{"\n"}{end}'
echo "== version =="
kubectl version -o json | python3 -c 'import json,sys;d=json.load(sys.stdin);print(d["serverVersion"]["gitVersion"])'
echo "== control export dirs =="
ls -ld /data/lab-longhorn-backup /data/lab-public 2>/dev/null || echo "backup/public dirs absent (create only with approval)"
findmnt -J -T /data -o TARGET,UUID,FSTYPE,OPTIONS
echo "== compute disk precheck (run per node over SSH) =="
echo "findmnt -J -T /data -o TARGET,UUID,FSTYPE,OPTIONS; sudo test -d /data/longhorn"
echo "== iSCSI =="
command -v iscsiadm || echo "iscsiadm missing"
systemctl is-active iscsid 2>/dev/null || true
echo "== existing Longhorn =="
kubectl get namespace longhorn-system 2>/dev/null || echo "namespace absent"
kubectl get storageclass lab-home-longhorn 2>/dev/null || echo "SC absent"
