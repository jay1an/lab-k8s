#!/usr/bin/env python3
"""Verify a local release without modifying it or accessing a cluster/daemon."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import uuid
import yaml

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            result.update(chunk)
    return result.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--release', required=True, type=Path)
    args = ap.parse_args()
    release = args.release.resolve()
    os.umask(0o077)
    out = ROOT / 'target/review-round9' / ('release-' + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, mode=0o700)
    manifest = json.loads((release / 'manifest.json').read_text())
    rows = []

    def record(name, passed, actual, expected):
        row = dict(name=name, passed=bool(passed), actual=actual, expected=expected)
        rows.append(row); print(json.dumps(row), flush=True)

    def path(value):
        if not isinstance(value, str) or not value:
            return None
        candidate = (release / value).resolve()
        if not candidate.is_relative_to(release):
            return None
        return candidate

    def run(name, argv, **kw):
        p = subprocess.run([str(a) for a in argv], capture_output=True, text=True, timeout=60, **kw)
        (out / (name + '.stdout')).write_text(p.stdout); (out / (name + '.stderr')).write_text(p.stderr)
        return p

    trees = []
    for key in ('sourceRef', 'frozenCodeRef'):
        trees.append(subprocess.check_output(['git', 'rev-parse', manifest[key] + '^{tree}'], cwd=ROOT, text=True).strip())
    product_paths = ('services', 'web/lab-portal', 'contracts', 'scripts/storage', 'deploy/storage',
                     'deploy/platform/new-pilot', 'deploy/platform/runtime', 'deploy/coder-candidate',
                     'deploy/lab-runtime', 'deploy/coder-pilot/workspace', 'deploy/candidate-config',
                     'deploy/lab-portal-candidate')
    product_trees = {}
    for product in product_paths:
        values = [subprocess.check_output(['git', 'rev-parse', manifest[key] + ':' + product], cwd=ROOT, text=True).strip()
                  for key in ('sourceRef', 'frozenCodeRef')]
        product_trees[product] = values
    proof = trees[0] == manifest.get('sourceTree') and trees[1] == manifest.get('frozenTree') and all(v[0] == v[1] for v in product_trees.values())
    record('frozen-source-tree-positive', proof,
           {'actual_trees': trees, 'product_trees_match': all(v[0] == v[1] for v in product_trees.values()),
            'product_paths': list(product_paths)}, 'declared trees are truthful and reviewed product trees match; packaging/docs may be added')

    covered, errors = set(), []
    for line in (release / 'SHA256SUMS').read_text().splitlines():
        value, name = line.split(None, 1); name = name.lstrip('* ')
        file = path(name); covered.add(name)
        if not file or not file.is_file() or digest(file) != value:
            errors.append(name)
    expected = {str(p.relative_to(release)) for p in release.rglob('*') if p.is_file() and p.name != 'SHA256SUMS'}
    missing = sorted(expected - covered)
    record('release-checksums-and-coverage-positive', not errors and not missing,
           {'entries': len(covered), 'errors': errors, 'unregistered_files': missing}, 'all payload files match checksums')

    binaries = []
    for component in manifest.get('components', []):
        if not component.get('binary'):
            continue
        file = path(component['binary'])
        with file.open('rb') as stream:
            header = stream.read(20)
        good = header[:6] == b'\x7fELF\x02\x01' and int.from_bytes(header[18:20], 'little') == 62
        binaries.append(dict(name=component['name'], amd64=good, executable=os.access(file, os.X_OK),
                             hash_matches=digest(file) == component.get('sha256')))
    record('service-binaries-positive', len(binaries) >= 4 and all(b['amd64'] and b['executable'] and b['hash_matches'] for b in binaries),
           {'binaries': binaries}, 'four linux/amd64 executable binaries match their manifest')
    runtime = path(manifest['runtimePack']['path'])
    p = run('runtime-pack', ['python3', ROOT / 'deploy/platform/runtime/build-pack.py', '--verify', runtime])
    record('runtime-pack-positive', p.returncode == 0 and json.loads(p.stdout).get('ok') is True,
           {'exit': p.returncode}, 'existing candidate verifier accepts runtime payload')

    # An isolated minimal template proves all three providers install from the
    # actual shipped mirror. Public registry installation is explicitly excluded.
    tf = out / 'offline-init'; tf.mkdir()
    (tf / 'main.tf').write_text('''terraform {
  required_providers {
    coder = { source = "coder/coder", version = "2.20.0" }
    kubernetes = { source = "hashicorp/kubernetes", version = "2.38.0" }
    external = { source = "hashicorp/external", version = "2.3.4" }
  }
}
''')
    rc = out / 'terraformrc'
    rc.write_text('provider_installation {\n filesystem_mirror {\n path = ' + json.dumps(str(runtime / 'providers')) +
                  '\n include = ["registry.terraform.io/*/*"]\n }\n direct { exclude = ["registry.terraform.io/*/*"] }\n}\n')
    env = dict(os.environ, TF_CLI_CONFIG_FILE=str(rc), CHECKPOINT_DISABLE='1', TF_IN_AUTOMATION='1')
    env.pop('TF_PLUGIN_CACHE_DIR', None)
    p = run('offline-providers', [runtime / 'bin/terraform', 'init', '-backend=false', '-input=false', '-no-color'], cwd=tf, env=env)
    record('three-offline-providers-positive', p.returncode == 0,
           {'exit': p.returncode}, 'actual coder/kubernetes/external mirror installs with registry fallback excluded')

    portal = manifest['portal']; html = path(portal['html'])
    meta = json.loads((html / 'build-metadata.json').read_text())
    files_valid = all((html / f['path']).is_file() and digest(html / f['path']) == f['sha256'] for f in meta['files'])
    good = meta.get('source_verified') is True and meta.get('dirty') is False and meta.get('environment') == 'production' and meta.get('fixture_allowed') is False
    record('production-portal-positive', good and files_valid and meta['source_ref'] == manifest['sourceRef'],
           {'environment': meta.get('environment'), 'dirty': meta.get('dirty'), 'files_valid': files_valid,
            'source_ref': meta.get('source_ref')}, 'clean verified production HTML belongs to source ref and matches file hashes')
    public = json.loads(path(portal['identityConfig']).read_text())
    exported = json.loads((release / 'identity-export/logout-config.json').read_text())
    expected_keys = {'issuer', 'client_id', 'end_session_endpoint', 'post_logout_redirect_uri'}
    record('public-logout-data-positive', public == exported and set(public) == expected_keys,
           {'matches_export': public == exported, 'field_names': sorted(public)}, 'public identity data matches reviewed exporter without secret fields')

    storage = next(c for c in manifest['components'] if c['name'] == 'lab-storage')
    entry = path(storage.get('entrypoint', storage.get('path', 'lab-storage/') + 'lab-storagectl'))
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1'); env.pop('LAB_STORAGE_REPO', None)
    storage_argv = [entry, '--help'] if entry and os.access(entry, os.X_OK) else ['python3', entry, '--help']
    p = run('storage-standalone-help', storage_argv, cwd=out, env=env)
    record('storage-tool-runs-from-release', p.returncode == 0,
           {'exit': p.returncode, 'missing_storage_contract': 'storage contract not found' in p.stderr},
           'storage CLI can import/help from the release with no source-checkout environment dependency')

    contexts = []
    for name in ('lab-policy', 'lab-runtime', 'lab-resources', 'lab-portal'):
        item = portal if name == 'lab-portal' else next(c for c in manifest['components'] if c['name'] == name)
        context = path(item.get('buildContext')); dockerfile = path(item.get('dockerfile'))
        contexts.append(dict(name=name, context_exists=bool(context and context.is_dir()),
                             dockerfile_exists=bool(dockerfile and dockerfile.is_file()), has_build_command=bool(item.get('buildCommand'))))
    record('service-image-contexts-present', all(x['context_exists'] and x['dockerfile_exists'] and x['has_build_command'] for x in contexts),
           {'contexts': contexts}, 'each service/portal declares an existing buildContext, dockerfile, buildCommand')
    delivery = portal.get('identityDelivery') or {}
    cm, patch = path(delivery.get('configMapManifest')), path(delivery.get('deploymentPatch'))
    bound = False
    if cm and cm.is_file() and patch and patch.is_file():
        cms = [d for d in yaml.safe_load_all(cm.read_text()) if d and d.get('kind') == 'ConfigMap']
        deployments = [d for d in yaml.safe_load_all(patch.read_text()) if d and d.get('kind') == 'Deployment']
        for config in cms:
            try:
                payload = json.loads(config.get('data', {}).get('identity-config.json', ''))
            except ValueError:
                continue
            if payload != public or config['metadata'].get('namespace') != 'lab-portal-candidate':
                continue
            for deployment in deployments:
                if deployment['metadata'].get('name') != 'lab-portal-candidate' or deployment['metadata'].get('namespace') != 'lab-portal-candidate':
                    continue
                pod = deployment['spec']['template']['spec']
                volumes = {v['name'] for v in pod.get('volumes', []) if v.get('configMap', {}).get('name') == config['metadata']['name']}
                for container in pod.get('containers', []):
                    if container.get('name') == 'portal':
                        bound |= any(v.get('name') in volumes and v.get('readOnly') is True
                                     and v.get('mountPath') == '/usr/share/nginx/html/identity-config.json'
                                     and v.get('subPath') == 'identity-config.json' for v in container.get('volumeMounts', []))
    record('portal-public-config-delivery-present', bound,
           {'configmap_exists': bool(cm and cm.is_file()), 'mount_patch_exists': bool(patch and patch.is_file()),
            'public_data_and_readonly_mount_match': bound},
           'matching public ConfigMap is readonly-mounted as the single identity-config.json file, without shadowing other HTML')
    steps = path(manifest.get('operatorSteps', 'README.md')); rebuild = path(manifest.get('packager'))
    record('release-operator-and-rebuild-entry-present', bool(steps and steps.is_file() and rebuild and rebuild.is_file()),
           {'operator_steps_exists': bool(steps and steps.is_file()), 'packager_exists': bool(rebuild and rebuild.is_file())},
           'actual operator steps and a rebuildable packaging entry are included')
    image_digests = [c.get('imageDigest') for c in manifest['components']] + [manifest['runtimePack'].get('imageDigest'), portal.get('imageDigest')]
    record('image-state-not-faked', all(x is None or re.fullmatch(r'sha256:[0-9a-f]{64}', x) for x in image_digests),
           {'images_built': manifest.get('images', {}).get('built'), 'digest_values_present': sum(x is not None for x in image_digests)},
           'unbuilt image digests remain null, independently of binary SHA256')
    summary = dict(release=str(release), passed=sum(r['passed'] for r in rows), failed=sum(not r['passed'] for r in rows),
                   rows=rows, cluster_write=False, source_ref=manifest['sourceRef'])
    (out / 'review.json').write_text(json.dumps(summary, indent=2))
    print(json.dumps({'out': str(out), 'passed': summary['passed'], 'failed': summary['failed']}))
    return 1 if summary['failed'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
