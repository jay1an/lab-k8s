"""Pinned offline bases shared by the central rollout and recovery rehearsal."""

from release_bundle import require

BASES = {
    'lab-policy': 'localhost/lab-policy@sha256:10bc5df1a39b5283cbcda23bb8a6835f08d761384d77b11b489630b4648bfcec',
    'lab-runtime': 'localhost/lab-runtime@sha256:22cf937fa53924a4c04ade9dde1b9b3782a13a26ea0f00755e56ce306b913a7b',
    'lab-resources': 'localhost/lab-resources@sha256:47753f55e43afef620969d85ef41d82cdaef2e752e5a7e9e22206c54ca575574',
}
SHELL_01 = 'localhost/lab-policy@sha256:ecdae6a84acf58fe4e312b0f31de3a3e9a31d1c5211856b5a765d5fc2d1b3238'


def installer_image(app):
    """Runtime runs on 01. The other two use the shell-equipped Policy base cached on 02."""
    require(app in BASES, 'unsupported service')
    return SHELL_01 if app == 'lab-runtime' else BASES['lab-policy']


def check_base(app, template):
    spec = template['spec']
    container, = spec['containers']
    node = spec['nodeSelector']['kubernetes.io/hostname']
    require(container['image'] == BASES[app] and
            node == ('lab-control-01' if app == 'lab-runtime' else 'lab-control-02'), 'base drift')


def service_template(bundle, template):
    """Rebuild a binary revision without consulting a QA account or a live cluster."""
    check_base(bundle.app, template)
    result = bundle.template(template)
    init, = [c for c in result['spec']['initContainers'] if c['name'] == 'install-release']
    init['image'] = installer_image(bundle.app)
    if bundle.app == 'lab-policy':
        serving, = result['spec']['containers']
        drain = {'preStop': {'sleep': {'seconds': 5}}}
        require(serving.get('lifecycle', drain) == drain, 'unexpected Policy lifecycle')
        serving['lifecycle'] = drain
    return result
