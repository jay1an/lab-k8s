#!/usr/bin/env python3
"""Read-only A1 site refresh. No server dry-run, Secret read or cluster writes."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import subprocess


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", required=True, type=Path)
    a = ap.parse_args()
    b = a.bundle.resolve()
    plan = json.loads((b / "PLAN.json").read_text())
    env = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}

    def get(*args):
        p = subprocess.run(["kubectl", "get", *args, "-o", "json"], env=env, capture_output=True, text=True, check=True, timeout=20)
        return json.loads(p.stdout)

    checks = []

    def check(name, passed):
        checks.append({"name": name, "passed": bool(passed)})

    cidrs = [ipaddress.ip_network(c) for item in get("servicecidrs")["items"] for c in item["spec"]["cidrs"]]
    used = {ip for s in get("services", "-A")["items"] for ip in s["spec"].get("clusterIPs", [])}
    check("static service IPs within actual CIDR and all unused", len(set(plan['addresses'].values())) == 5 and all(ip not in used and any(ipaddress.ip_address(ip) in c for c in cidrs) for ip in plan['addresses'].values()))
    ns = {d['metadata']['name'] for d in get('namespaces')['items']}
    check("four candidate namespaces not yet present", not (set(plan['namespaces_new']) & ns))
    check("A0 Coder namespace retained", 'lab-coder-official' in ns)
    pg = get('pod','postgres-0','-n','lab-candidate-r8')
    check("existing A0 PostgreSQL ready with zero restarts", pg['status']['phase']=='Running' and all(c['ready'] and c['restartCount']==0 for c in pg['status']['containerStatuses']))
    pvcs = get('pvc','-A')['items']
    check("existing A0 runtime pack remains Bound", any(d['metadata']['namespace']=='lab-coder-official' and d['metadata']['name']=='lab-platform-runtime' and d['status']['phase']=='Bound' and d['spec']['volumeName']=='lab-candidate-r8-runtime' for d in pvcs))
    check("Coder namespace has no earlier A1 deployments/services", not get('deployments','-n','lab-coder-official')['items'] and not get('services','-n','lab-coder-official')['items'])
    nodes = get('nodes')['items']
    check("all three nodes Ready", len(nodes)==3 and all(any(c['type']=='Ready' and c['status']=='True' for c in d['status']['conditions']) for d in nodes))
    old = get('deployments,statefulsets,daemonsets','-A')['items']
    old = [d for d in old if d['metadata']['namespace'] in ('lab-coder-pilot','lab-coder-telemetry','lab-portal')]
    check("all eleven retired controllers remain stopped", len(old)==11 and all(d['spec'].get('replicas',0)==0 for d in old if d['kind']!='DaemonSet') and all(d['status'].get('desiredNumberScheduled',0)==0 for d in old if d['kind']=='DaemonSet'))
    check("new read-only Resources ClusterRole/Binding names unused", not any(d['metadata']['name']=='lab-resources-read' for d in get('clusterroles')['items']) and not any(d['metadata']['name']=='lab-resources-read' for d in get('clusterrolebindings')['items']))
    result={'read_only':True,'passed':sum(c['passed'] for c in checks),'failed':sum(not c['passed'] for c in checks),'checks':checks,'secrets_read':False,'server_dry_run':False}
    target=b/'evidence/preflight.json';target.write_text(json.dumps(result,indent=2)+'\n');target.chmod(0o600)
    print(json.dumps(result))
    raise SystemExit(1 if result['failed'] else 0)


if __name__=='__main__':
    main()
