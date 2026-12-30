"""Check the portal inventory offline or refresh it from cached official images."""

import argparse
import json
from pathlib import Path
import re
import sys
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
from compute_fleet import COMPUTE
from r71.versions import CATALOG, TEMPLATES
from recovery02 import kube
from workspace_catalog import PROFILES

INVENTORY = ROOT / 'web/lab-portal/src/lib/workspace_components.json'
TEMPLATES_DIR = ROOT / 'deploy/workspace-templates'
BOOTSTRAP = ROOT / 'deploy/workspace-images/student-env/student_env.py'


def images():
    profiles = json.loads((TEMPLATES_DIR / 'profiles.json').read_text())
    kube.require(TEMPLATES.keys() == PROFILES.keys(), 'workspace releases changed')
    for slug, version in TEMPLATES.items():
        profile = profiles[slug]
        for environment, source in profile['image_catalog'].items():
            kube.require(re.fullmatch(r'lab\.local/[\w.-]+@sha256:[0-9a-f]{64}', source), 'unpinned image')
            identity = dict(template_slug=slug, template_version_id=version, environment=environment,
                            pool=PROFILES[slug]['pool'], jupyter=profile['environment_jupyterlab'][environment],
                            image_digest=source.split('@')[1])
            yield identity, source


def validate(inventory):
    expected = [identity for identity, _ in images()]
    kube.require(expected and len(inventory) == len(expected), 'incomplete workspace inventory')
    for entry, identity in zip(inventory, expected):
        kube.require(entry.keys() == identity.keys() | {'os', 'tools', 'packages'}
                     and identity.items() <= entry.items(), 'refresh workspace components for this release')
        tools, packages = entry['tools'], entry['packages']
        kube.require(entry['os'] and {'Python', 'VS Code', 'code-server', 'Git'} <= tools.keys()
                     and ('JupyterLab' in tools) == identity['jupyter'] and 'pip' in packages, 'missing components')
        if identity['pool'] != 'cpu':
            kube.require(tools.get('CUDA') and tools.get('cuDNN')
                         and tools.get('PyTorch') == packages['torch'], 'inconsistent GPU software')
        kube.require(all(re.fullmatch(r'[a-z0-9][a-z0-9-]*', k) for k in packages)
                     and all(re.fullmatch(r'[0-9][a-zA-Z0-9.+_!-]*', v)
                             for v in [*tools.values(), *packages.values()]), 'unexpected tool output')


def verify_pins():
    kube.context()
    catalog = json.loads(kube.get('lab-policy', 'configmap', CATALOG)['data']['images.json'])
    for identity, _ in images():
        matches = [
            env for tpl in catalog['templates'] for env in tpl['environments']
            if tpl['template_slug'] == identity['template_slug']
            and tpl['template_version_id'] == identity['template_version_id']
            and env['environment'] == identity['environment']
        ]
        kube.require(len(matches) == 1 and all(matches[0][key] == identity[key]
                     for key in ('pool', 'jupyter', 'image_digest')), 'catalog does not match reviewed image')


def probe_spec(node, source):
    env = {'HOME': '/tmp/student', 'LAB_ENV_WORKSPACE_ID': str(uuid.uuid4()),
           'LAB_ENV_IMAGE_DIGEST': source.split('@')[1], 'NVIDIA_VISIBLE_DEVICES': 'void',
           'OPENBLAS_NUM_THREADS': '1'}
    return {
        'nodeSelector': {'kubernetes.io/hostname': node},
        'restartPolicy': 'Never', 'activeDeadlineSeconds': 180,
        'automountServiceAccountToken': False, 'enableServiceLinks': False,
        'securityContext': {'runAsNonRoot': True, 'runAsUser': 10000, 'runAsGroup': 10000,
                            'fsGroup': 10000, 'seccompProfile': {'type': 'RuntimeDefault'}},
        'volumes': [{'name': 'tmp', 'emptyDir': {'medium': 'Memory', 'sizeLimit': '380Mi'}}],
        'containers': [{
            'name': 'inspect', 'image': source, 'imagePullPolicy': 'Never', 'command': ['sleep', '150'],
            'resources': {'requests': {'memory': '128Mi', 'cpu': '50m'}, 'limits': {'memory': '1400Mi', 'cpu': '1'}},
            'securityContext': {'readOnlyRootFilesystem': True, 'allowPrivilegeEscalation': False,
                                'capabilities': {'drop': ['ALL']}},
            'volumeMounts': [{'name': 'tmp', 'mountPath': '/tmp'}],
            'env': [{'name': k, 'value': v} for k, v in env.items()],
        }],
    }


def inspect(ns, node, index, identity, source):
    name = 'components-' + str(index)
    created = kube.create(ns, 'Pod', name, probe_spec(node, source))

    def ready():
        pod = kube.get(ns, 'pod', name)
        kube.require(created['metadata']['uid'] == pod['metadata']['uid'], 'probe replaced')
        if pod['status']['phase'] != 'Running':
            return False
        actual = pod['status']['containerStatuses'][0]['imageID']
        kube.require(actual.endswith(identity['image_digest']), 'unexpected image')
        return True

    kube.wait_for(ready, 'component probe unavailable', 45)
    result = kube.execute(ns, name, 'inspect', 'sh', '-ec', (HERE / 'activate.sh').read_text(),
                          'probe', identity['pool'], (HERE / 'read_versions.py').read_text(),
                          data=BOOTSTRAP.read_bytes(), timeout=95)
    return identity | json.loads(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--refresh-from', choices=sorted(COMPUTE), help='probe a compute node and update local JSON')
    node = parser.parse_args().refresh_from
    if node:
        verify_pins()
        with kube.isolated_namespace() as ns:
            inventory = [inspect(ns, node, index, identity, source)
                         for index, (identity, source) in enumerate(images())]
        validate(inventory)
        INVENTORY.write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + '\n')
    inventory = json.loads(INVENTORY.read_text())
    validate(inventory)
    for item in inventory:
        print('PASS', item['environment'], 'Python', item['tools']['Python'], len(item['packages']), 'packages')


if __name__ == '__main__':
    main()
