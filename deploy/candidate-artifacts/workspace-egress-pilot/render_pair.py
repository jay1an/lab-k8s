#!/usr/bin/env python3
"""Render two independent public-HTTPS egress policies for CPU/GPU test Pods.

Each item selects only one workspace's managed Pods. The renderer refuses
duplicate/empty/invalid targets; rollback is deleting the rendered List.
"""
import argparse, json
from ipaddress import IPv4Network, collapse_addresses
from uuid import UUID

NON_PUBLIC = ("0.0.0.0/8","10.0.0.0/8","100.64.0.0/10","127.0.0.0/8","169.254.0.0/16",
    "172.16.0.0/12","192.0.0.0/24","192.0.2.0/24","192.88.99.0/24","192.168.0.0/16",
    "198.18.0.0/15","198.51.100.0/24","203.0.113.0/24","224.0.0.0/4","240.0.0.0/4")
CLUSTER = ("10.244.0.0/16","10.96.0.0/12","192.168.1.205/32","169.254.169.254/32")

def uuid(v,label):
    try: p=UUID(v)
    except Exception: raise argparse.ArgumentTypeError(label+" must be a UUID")
    if not p.int: raise argparse.ArgumentTypeError(label+" must be nonzero")
    return str(p)

def item(owner, workspace, label, excludes):
    namespace="coder-u-"+owner
    excepts=[str(n) for n in collapse_addresses([*(IPv4Network(x) for x in NON_PUBLIC),
        *(IPv4Network(x) for x in CLUSTER), *(IPv4Network(x) for x in excludes)])]
    if any(IPv4Network(x).prefixlen == 0 for x in excepts):
        raise ValueError("no public destinations remain")
    return {"apiVersion":"networking.k8s.io/v1","kind":"NetworkPolicy",
      "metadata":{"name":"lab-egress-r43-"+label+"-"+workspace[:8],"namespace":namespace,
        "labels":{"app.kubernetes.io/part-of":"lab-workspace-egress-r43",
                  "lab.example/egress-pilot":"r43"},
        "annotations":{"lab.example/owner-id":owner,"lab.example/workspace-id":workspace,
                       "lab.example/scope":"r43-"+label+"-public-https-443"}},
      "spec":{"podSelector":{"matchLabels":{"app":"coder-workspace",
          "lab.example/managed-by":"lab-runtime","lab.example/workspace-id":workspace,
          "lab.example/owner-id":owner}},
        "policyTypes":["Egress"],
        "egress":[{"to":[{"ipBlock":{"cidr":"0.0.0.0/0","except":excepts}}],
                    "ports":[{"protocol":"TCP","port":443}]}]}}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cpu-owner",required=True); ap.add_argument("--cpu-workspace",required=True)
    ap.add_argument("--gpu-owner",required=True); ap.add_argument("--gpu-workspace",required=True)
    ap.add_argument("--exclude-cidr",action="append",default=[]); ap.add_argument("--write")
    a=ap.parse_args()
    try:
        cpu_o=uuid(a.cpu_owner,"cpu-owner"); cpu_w=uuid(a.cpu_workspace,"cpu-workspace")
        gpu_o=uuid(a.gpu_owner,"gpu-owner"); gpu_w=uuid(a.gpu_workspace,"gpu-workspace")
    except argparse.ArgumentTypeError as e: ap.error(str(e))
    if (cpu_o,cpu_w)==(gpu_o,gpu_w): ap.error("CPU and GPU targets must differ")
    try:
        doc={"apiVersion":"v1","kind":"List","items":[
            item(cpu_o,cpu_w,"cpu",a.exclude_cidr),item(gpu_o,gpu_w,"gpu",a.exclude_cidr)]}
    except (ValueError,argparse.ArgumentTypeError) as e: ap.error(str(e))
    text=json.dumps(doc,indent=2)+"\n"
    if a.write: open(a.write,"w").write(text)
    print(text,end="")

if __name__=="__main__": main()
