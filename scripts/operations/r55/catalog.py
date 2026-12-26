"""Snapshot the approved R54 mappings. Policy also verifies published versions and active Coder parameters per request."""

import base64
import json
import sys

import requests
from pathlib import Path

root = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(root / 'scripts/operations/r54'), str(root / 'scripts/operations')]
from workspace_catalog import PROFILES, checked_parameters
from online import r, w, k, t, version, require
from r52 import accept as g

old = 'localhost/lab-policy@sha256:ae4be608a64804246c62e3c87a231247cc7eba378ab6db7d5b3d38f712890886'
new = 'localhost/lab-policy@sha256:10bc5df1a39b5283cbcda23bb8a6835f08d761384d77b11b489630b4648bfcec'
refs = {
    'cpu-dev-diagnostics-r26': 'lab.local/cpu-dev-diag@sha256:9dac23335e7a9af7548a2cb70b8f88d96145dcb372a710a3d20ac0596a764737',
    'cpu-vscode-web-v4-145-2': 'lab.local/workspace-cpu-vscode-web@sha256:8b4e536d0bf65ee5b567ea839a399e6426d71c6ba7483d5f9327fc740fe04bab',
    'gpu-t4-pytorch-r33': 'lab.local/gpu-dev@sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed',
}
labels = {
    'cpu-dev-diagnostics-r26': 'CPU 通用 · JupyterLab',
    'cpu-vscode-web-v4-145-2': 'CPU · VS Code',
    'gpu-t4-pytorch-r33': 'GPU · PyTorch',
}
P = g.P
admin = P + '/admin/environments'


def catalog(versions=None):
    token = base64.b64decode(
        json.loads(k('-n', 'lab-policy', 'get', 'secret', 'lab-policy-coder-read', '-o', 'json'))['data'][
            'token'
        ]
    ).decode()
    with requests.Session() as session:
        session.trust_env = False
        session.headers['Coder-Session-Token'] = token

        def read(path):
            res = session.get(t.base + '/api/v2/' + path, timeout=15, allow_redirects=False)
            require(res.status_code == 200, 'template lookup')
            return res.json()

        templates = []
        require(set(r.pins) == set(PROFILES), 'verify the complete set of interactive templates')
        for name in r.pins:
            cpu = PROFILES[name]['pool'] == 'cpu'
            require(cpu == (name == r.cpu), 'workspace pool changed')
            tid = r.old[name]['template_id']
            vid = version(name) if versions is None else versions[name]
            tpl = read('templates/' + tid)
            require(tpl['active_version_id'] == vid and tpl['name'] == name, 'active version changed')
            path = 'templateversions/' + vid
            variables = {v['name']: v['value'] for v in read(path + '/variables') if not v['sensitive']}
            params, hardware = checked_parameters(PROFILES[name], read(path + '/rich-parameters'))
            images = json.loads(variables['image_catalog'])
            expected = {k: v for k, v in refs.items() if k.startswith('cpu-') == cpu}
            require(
                images == expected
                and set(expected) == {o['value'] for o in params['environment']['options']},
                'unapproved mapping',
            )
            rows = []
            for key, ref in expected.items():
                jupyter = json.loads(variables['environment_jupyterlab'])[key]
                default = key == variables['default_environment']
                require(jupyter == default == (key != 'cpu-vscode-web-v4-145-2'), 'flags changed')
                rows.append(
                    dict(
                        environment=key,
                        label=labels[key],
                        default=default,
                        jupyter=jupyter,
                        image_digest=ref.split('@')[1],
                        **hardware,
                    )
                )
            templates.append(
                dict(template_slug=name, template_id=tid, template_version_id=vid, environments=rows)
            )
    return dict(version=1, templates=templates)


def register(cat, release='r55', *, verify_only=False):
    """Publish after the corresponding template trials or verify without writes."""
    reasons = {
        'r55': 'R55 reviewed R54 template',
        'r58': 'R58 verified CLI and template',
        'r71': 'R71 verified Python activation and experiment file selection',
        'r73': 'R73 verified workspace status in Jupyter, VS Code and GPU terminals',
        'r79': 'R79 verified student access, retained storage and workspace training launcher',
    }
    require(release in reasons, 'unknown release')
    (a,) = [x for x, roles in g.p.cloud['accounts']() if x['username'] == 'r8-admin' and 'admin' in roles]
    with w.login(a) as s:
        s.headers['X-CSRF-Token'] = w.unquote(next(c.value for c in s.cookies if c.name == 'csrf_token'))
        envs = {e['environment_id']: e for e in g.api(s, admin)['items']}
        for tpl in cat['templates']:
            cpu = tpl['template_slug'] == r.cpu
            for item in tpl['environments']:
                key = item['environment']
                eid = key if cpu else 'gpu-t4-pytorch'
                series = 'cpu-dev' if cpu else 'pytorch-gpu'
                if eid not in envs:
                    require(
                        cpu and not verify_only and release in ('r55', 'r58'), 'missing environment series'
                    )
                    envs[eid] = g.post(
                        s, admin, dict(environment_id=eid, series=series, name=item['label'])
                    )
                require(envs[eid]['series'] == series, 'series conflict')
                route = admin + '/' + eid + '/versions'
                opt = dict(
                    template_slug=tpl['template_slug'],
                    coder_environment_value=key,
                    **{k: item[k] for k in ('pool', 'gpu_type_ids', 'max_gpu_cards')},
                )
                data = dict(
                    version_label=release + '-' + tpl['template_version_id'][:8],
                    image_ref=refs[key],
                    build_evidence='Coder ' + tpl['template_version_id'] + ' image_catalog ' + key,
                    verification_evidence='docs/reports/COORDINATOR-R55-PREFLIGHT.md'
                    if not item['jupyter']
                    else 'docs/reports/COORDINATOR-R54-ONLINE.md',
                    coder_template_id=tpl['template_id'],
                    coder_template_version_id=tpl['template_version_id'],
                    creation_options=[opt],
                )
                if release == 'r58':
                    data['verification_evidence'] = 'docs/reports/COORDINATOR-R58-LIVE.md'
                if release in ('r71', 'r73', 'r79'):
                    data['verification_evidence'] = (
                        f'docs/reports/COORDINATOR-{release.upper()}-TEMPLATES.md'
                    )
                if not cpu:
                    data.update(pytorch_version='2.7.1+cu128', cuda_version='12.8')
                found = [
                    v
                    for v in envs[eid].get('versions') or []
                    if v['version_label'] == data['version_label']
                ]
                require(
                    len(found) <= 1 and (not verify_only or (found and found[0]['status'] == 'published')),
                    'no unique published version for ' + key,
                )
                v = found[0] if found else g.post(s, route, data)
                require(
                    all(
                        v.get(k) == data[k]
                        for k in (
                            'image_ref',
                            'coder_template_id',
                            'coder_template_version_id',
                            'creation_options',
                        )
                    ),
                    'draft conflict',
                )
                if v['status'] == 'draft':
                    v = g.post(s, route + '/' + v['version_id'] + '/publish', dict(reason=reasons[release]))
                require(v['status'] == 'published', 'publish failed')
                print('Verified published version', key)


def public_items(cat):
    return [
        dict(
            template_slug=t['template_slug'],
            template_version_id=t['template_version_id'],
            **{k: v for k, v in item.items() if k != 'image_digest'},
        )
        for t in cat['templates']
        for item in t['environments']
    ]


def verify(cat):
    expected = public_items(cat)
    with w.login(w.a) as s:
        got = g.api(s, P + '/workspace-images')['items']
        require(
            sorted(got, key=lambda x: x['environment']) == sorted(expected, key=lambda x: x['environment']),
            'unexpected catalog ' + str([i.get('environment') for i in got]),
        )
        print('PASS three approved images')
    with requests.Session() as s:
        s.trust_env = False
        require(
            s.get(t.base + P + '/workspace-images', timeout=12, allow_redirects=False).status_code == 401,
            'anonymous',
        )
    print('PASS anonymous denied')
