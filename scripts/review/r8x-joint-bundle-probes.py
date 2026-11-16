#!/usr/bin/env python3
"""Check final bundle references using existing, explicitly synthetic QA fixtures.

Run r8p-execution-probes.py first, then pass its output directory. Nothing is
applied or sent to a cluster. Network checks inspect explicit rules only; node
traffic exceptions and actual CNI/NAT behavior require joint live verification.
"""
import argparse
import copy
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import uuid
import yaml

ROOT = Path(__file__).resolve().parents[2]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--execution-fixture', required=True, type=Path)
    args = ap.parse_args()
    fixture = args.execution_fixture.resolve()
    if not fixture.is_relative_to(ROOT / 'target'):
        raise SystemExit('Use the owned synthetic execution fixture under this checkout target directory')
    os.umask(0o077)
    out = ROOT / 'target/review-round8x' / ('joint-' + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, mode=0o700)
    sources = yaml.safe_load((fixture / 'synthetic-images.sources.yaml').read_text())
    docs = []
    for component in sources['stages']['A']:
        for name in component.get('paths', []):
            source = Path(name).resolve()
            if not source.is_relative_to(ROOT / 'target'):
                raise SystemExit('Synthetic producer inputs must stay inside target')
            docs.extend(d for d in yaml.safe_load_all(source.read_text()) if d)
    docs.extend(d for d in yaml.safe_load_all((fixture / 'coder.yaml').read_text()) if d)
    namespaces, refs, images = set(), {}, {}
    for doc in docs:
        ns = doc['metadata'].get('namespace')
        if ns:
            namespaces.add(ns)
        if doc.get('kind') not in ('Deployment', 'StatefulSet', 'DaemonSet', 'Job'):
            continue
        pod = doc['spec']['template']['spec']
        for container in pod.get('containers', []) + pod.get('initContainers', []):
            image = container['image']
            images[image] = {'sha256': image.rsplit('@sha256:', 1)[-1], 'source_ref': 'synthetic-local-review-only'}
            for item in container.get('env', []):
                ref = item.get('valueFrom', {}).get('secretKeyRef')
                if ref:
                    refs.setdefault((ns, ref['name']), set()).add(ref['key'])
            for item in container.get('envFrom', []):
                if 'secretRef' in item:
                    refs.setdefault((ns, item['secretRef']['name']), set())
        for volume in pod.get('volumes', []):
            if 'secret' in volume:
                ref = volume['secret']
                refs.setdefault((ns, ref['secretName']), set()).update(i['key'] for i in ref.get('items', []))
    existing = [dict(kind='Namespace', name=n, reason='synthetic fixture', source='local-synthetic-not-cluster')
                for n in sorted(namespaces)]
    existing += [dict(kind='Secret', namespace=ns, name=name, keys=sorted(keys),
                      reason='synthetic fixture', source='local-synthetic-not-cluster')
                 for (ns, name), keys in sorted(refs.items())]
    ex = out / 'existing-objects.yaml'; ex.write_text(yaml.safe_dump(existing))
    prov = out / 'image-provenance.yaml'; prov.write_text(yaml.safe_dump({'images': images}))
    rows = []

    def record(name, passed, actual, expected):
        row = dict(name=name, passed=passed, actual=actual, expected=expected)
        rows.append(row); print(json.dumps(row), flush=True)

    def render(label, evidence, manifest):
        target = out / 'platform'
        argv = ['sh', 'deploy/coder-candidate/platform/render-platform.sh', '--stage', 'A', '--out', str(target),
                '--sources', str(manifest), '--coder-inputs', 'deploy/coder-candidate/inputs.example.env',
                '--tls-dir', str(fixture / 'tls-a'), '--existing-objects', str(evidence), '--image-provenance', str(prov)]
        p = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True, timeout=40)
        (out / (label + '.stdout')).write_text(p.stdout); (out / (label + '.stderr')).write_text(p.stderr)
        return p, target / 'stage-A.yaml'

    manifest = fixture / 'synthetic-images.sources.yaml'
    p, bundle = render('complete-positive', ex, manifest)
    record('complete-synthetic-inputs-render-positive', p.returncode == 0 and bundle.exists(),
           {'exit': p.returncode, 'apply_file': bundle.exists()}, 'actual producers plus explicitly synthetic external inputs render')
    if p.returncode:
        raise RuntimeError('Positive control failed; inspect private logs before drawing conclusions')
    actual = [d for d in yaml.safe_load_all(bundle.read_text()) if d]
    wrong = copy.deepcopy(existing)
    for item in wrong:
        if item.get('kind') == 'Secret' and item.get('name') == 'coder-secrets':
            item['keys'] = ['wrong-key']
    bad = out / 'wrong-secret-key.yaml'; bad.write_text(yaml.safe_dump(wrong))
    p, bundle = render('wrong-secret-key', bad, manifest)
    record('existing-secret-evidence-must-have-required-keys', p.returncode != 0 and not bundle.exists(),
           {'exit': p.returncode, 'apply_file': bundle.exists()}, 'reject evidence declaring only wrong-key')
    # Seed a successful result independently; do not rely on the wrong-key bug.
    p, bundle = render('positive-before-stale-check', ex, manifest)
    if p.returncode or not bundle.exists():
        raise RuntimeError('Could not seed a valid result for the stale-file counterexample')
    p, bundle = render('missing-source', ex, out / 'nonexistent-sources.yaml')
    record('missing-source-removes-previous-apply-file', p.returncode != 0 and not bundle.exists(),
           {'exit': p.returncode, 'stale_apply_file': bundle.exists()}, 'refusal leaves no previous deployable result')

    def selected(selector, labels):
        if selector.get('matchExpressions'):
            raise RuntimeError('This fixture requires a selector evaluator for matchExpressions')
        return all(labels.get(k) == v for k, v in selector.get('matchLabels', {}).items())

    def explicitly_allows(direction, namespace, labels, port, ip):
        policies = [d for d in actual if d.get('kind') == 'NetworkPolicy'
                    and d['metadata'].get('namespace') == namespace
                    and direction in d['spec'].get('policyTypes', [])
                    and selected(d['spec'].get('podSelector', {}), labels)]
        for policy in policies:
            for rule in policy['spec'].get(direction.lower(), []):
                if rule.get('ports') and not any(p.get('port') == port and p.get('protocol', 'TCP') == 'TCP' for p in rule['ports']):
                    continue
                peers = rule.get('from' if direction == 'Ingress' else 'to')
                if not peers:
                    return True
                for peer in peers:
                    if not peer:
                        return True
                    if 'ipBlock' in peer:
                        block = peer['ipBlock']
                        if ipaddress.ip_address(ip) in ipaddress.ip_network(block['cidr']) and not any(
                                ipaddress.ip_address(ip) in ipaddress.ip_network(x) for x in block.get('except', [])):
                            return True
        return False

    policy = next(d for d in actual if d.get('kind') == 'Deployment' and d['metadata']['name'] == 'lab-policy')
    allowed = explicitly_allows('Ingress', 'lab-policy', policy['spec']['template']['metadata']['labels'], 8099, '10.0.0.179')
    record('policy-public-has-explicit-gateway-allow-rule', allowed,
           {'explicit_rule': allowed, 'gateway_ip': '10.0.0.179', 'port': 8099},
           'the planned cross-node gateway path has an explicit ingress rule; live NAT/CNI still needs verification')
    coder = next(d for d in actual if d.get('kind') == 'Deployment' and d['metadata']['name'] == 'coder')
    allowed = explicitly_allows('Egress', 'lab-coder-official', coder['spec']['template']['metadata']['labels'], 443, '10.0.0.179')
    record('coder-https-issuer-path-needs-live-verification', None,
           {'explicit_https_rule': allowed, 'gateway_ip': '10.0.0.179', 'port': 443,
            'local_node_exception_may_apply': True},
           'informational: DNS, trusted CA, node exception and actual CNI behavior require joint verification; not a proved denial')
    result = dict(rows=rows, passed=sum(x['passed'] is True for x in rows), failed=sum(x['passed'] is False for x in rows),
                  unverified=sum(x['passed'] is None for x in rows), cluster_write=False, fixture_inputs_synthetic=True,
                  code_ref=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip())
    (out / 'review.json').write_text(json.dumps(result, indent=2))
    print(json.dumps({'out': str(out), 'passed': result['passed'], 'failed': result['failed'], 'unverified': result['unverified']}))
    return 1 if result['failed'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
