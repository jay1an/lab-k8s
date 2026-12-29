"""One bounded, read-only projection for Policy. No public or host API listener.

The release creates the named ConfigMap. The existing operator collector can
replace only that object at the resourceVersion it just validated. No user
or volume names are published, and no locations or grants consume these data.
"""
import json
import re
import subprocess

NAME = 'lab-mounted-disks-v1'
NAMESPACE = 'lab-policy'
LABELS = {'app.kubernetes.io/managed-by': 'lab-storage-samples'}
FILE = 'samples.json'
LIMIT = 512 * 1024


def template():
    return {'apiVersion': 'v1', 'kind': 'ConfigMap',
            'metadata': {'name': NAME, 'namespace': NAMESPACE, 'labels': LABELS},
            'data': {FILE: encode(0, 0, 0, {})}}


def encode(now, expected, sampled, readings):
    text = json.dumps({'version': 1, 'at': now, 'mounted': expected, 'sampled': sampled, 'volumes': readings},
                      sort_keys=True, separators=(',', ':'), allow_nan=False)
    if len(text) > LIMIT:
        raise ValueError('volume sample size limit')
    return text


def decode(config):
    meta = config['metadata']
    if (config.get('kind') != 'ConfigMap' or config.get('apiVersion') != 'v1'
            or meta['name'] != NAME or meta['namespace'] != NAMESPACE or meta.get('labels') != LABELS
            or any(meta.get(k) for k in ('deletionTimestamp', 'ownerReferences', 'finalizers', 'annotations'))
            or config.get('immutable') or config.get('binaryData') or config['data'].keys() != {FILE}
            or not meta.get('resourceVersion') or not meta.get('uid') or len(config['data'][FILE]) > LIMIT):
        raise ValueError('unexpected mounted disk projection')
    data = json.loads(config['data'][FILE])
    if (data.keys() != {'version', 'at', 'mounted', 'sampled', 'volumes'} or data['version'] != 1
            or any(type(data[field]) is not int or data[field] < 0 for field in ('at', 'mounted', 'sampled'))
            or data['sampled'] > data['mounted'] or not isinstance(data['volumes'], dict)
            or not all(re.fullmatch('[0-9a-f]{64}', key) for key in data['volumes'])):
        raise ValueError('unexpected mounted disk samples')
    return data


def read(query):
    return query('configmap', NAME, '-n', NAMESPACE, '-o', 'json')


def save(query, context, now, live, expected, fresh, merge):
    config = read(query)
    previous = decode(config)
    if previous['at'] >= now:
        return
    readings = merge(previous['volumes'], now, live, fresh)
    body = template()
    for field in ('resourceVersion', 'uid'):
        body['metadata'][field] = config['metadata'][field]
    body['data'][FILE] = encode(now, expected, len(fresh), readings)
    result = subprocess.run(['/usr/bin/kubectl', '--context', context, '--request-timeout=7s',
                             '-n', NAMESPACE, 'replace', '-f', '-', '-o', 'json'],
                            input=json.dumps(body).encode(), capture_output=True, timeout=12, check=True)
    updated = json.loads(result.stdout)
    decode(updated)
    if updated['data'] != body['data'] or updated['metadata']['uid'] != body['metadata']['uid']:
        raise RuntimeError('mounted disk projection update mismatch')
