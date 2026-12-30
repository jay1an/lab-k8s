"""Read-only checks for the Nextcloud ZIP worker, separate from the 01 receiver."""
import json

import paper_receiver as receiver
from . import check

NAMESPACE = 'lab-cloud'
OWNER = {'lab.example/managed': 'cloud-02'}
CONFIGS = {
    receiver.OLD: 'paper-v2-a35510d7f0e61742',
    receiver.NEW: 'paper-v2-2d8e95a51263e9a9',
}
PATHS = (*receiver.UNCHANGED, receiver.MODULE)
ITEMS = [{'key': path.replace('/', '_'), 'path': path} for path in PATHS]
MOUNT = {'name': 'papers-code', 'mountPath': '/opt/lab-papers', 'readOnly': True}


def validate_files(digests):
    pin = digests.get(receiver.MODULE)
    if pin not in CONFIGS or digests != {**receiver.UNCHANGED, receiver.MODULE: pin}:
        raise ValueError('unexpected paper export files')
    return pin


def validate_config(obj, name):
    """A name alone cannot prove the contents of a recreated ConfigMap."""
    meta, data = obj['metadata'], obj['data']
    expected = 'paper-v2-' + receiver.digest(json.dumps(data, sort_keys=True).encode())[:16]
    if (meta['name'] != name or expected != name or meta.get('namespace') != NAMESPACE
            or meta.get('labels') != OWNER or meta.get('deletionTimestamp')
            or obj.get('immutable') is not True or obj.get('binaryData')
            or set(data) != {item['key'] for item in ITEMS}):
        raise ValueError('invalid export ConfigMap')
    pin = validate_files({item['path']: receiver.digest(data[item['key']].encode()) for item in ITEMS})
    if CONFIGS[pin] != name:
        raise ValueError('unrecognized export version')
    return pin


def projection(config, mounts):
    name = config['name']
    if (name not in CONFIGS.values() or config.get('defaultMode') != 0o644 or config.get('optional')
            or sorted(config['items'], key=lambda item: item['path']) != sorted(ITEMS, key=lambda item: item['path'])
            or [m for m in mounts if m['name'] == MOUNT['name']] != [MOUNT]):
        raise ValueError('unexpected export mount')
    return name


def deployed(kube):
    """Only project volume metadata. Fetch one known code map, never list other maps."""
    def mounted(kind, name, spec):
        fields = ('{' + spec + '.volumes[?(@.name=="papers-code")].configMap}'
                  + '{"\\t"}{' + spec + '.containers[?(@.name=="app")].volumeMounts}')
        row = kube.get(kind, name, '-n', NAMESPACE, output='jsonpath=' + fields)
        config, mounts = row.split('\t')
        return projection(json.loads(config), json.loads(mounts))

    name = mounted('statefulset', 'cloud', '.spec.template.spec')
    if mounted('pod', 'cloud-0', '.spec') != name:
        raise ValueError('export template and running instance differ')
    return validate_config(kube.get('configmap', name, '-n', NAMESPACE), name)


def export_status(kube):
    pin = deployed(kube)
    yield check('paper_export', '网盘论文批量导出', pin == receiver.NEW,
                f'{pin[:12]}，模板与运行实例的只读程序一致',
                f'正在使用回退版 {pin[:12]}，目标版本 {receiver.NEW[:12]}，请核对维护记录',
                warning=True)


def mounted_files(php):
    """Check the projection from inside the PHP container as the application user."""
    raw = php(r"""
        $files = [];
        foreach (json_decode($argv[1], true, 8, JSON_THROW_ON_ERROR) as $file) {
            $path = '/opt/lab-papers/'.$file;
            if (!is_file($path) || is_writable($path) || filesize($path) > 131072) exit(42);
            $files[$file] = hash_file('sha256', $path);
        }
        echo json_encode($files, JSON_THROW_ON_ERROR);
    """, json.dumps(PATHS))
    return validate_files(json.loads(raw))
