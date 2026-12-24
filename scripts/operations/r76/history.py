"""Check whether the history entry is a precise, idle copy. No live dependencies."""
import copy
import re

from exchange_release import require


def obsolete(row, deployment, template, pods):
    meta = row['metadata']
    dep = deployment['metadata']
    labels = meta.get('labels', {})
    name = meta['name']
    # This copy may have been scheduled in the past. Both actual and desired
    # counts must be exactly zero at its latest observed generation.
    spec, status = row['spec'], row.get('status', {})
    if spec.get('replicas') != 0 or status.get('replicas') != 0:
        return False
    if spec['template']['spec'] != template['spec']:
        return False
    refs = meta.get('ownerReferences', [])
    suffix = labels.get('pod-template-hash', '')
    expected = copy.deepcopy(template)
    expected['metadata']['labels']['pod-template-hash'] = suffix
    require(re.fullmatch('[a-z0-9]{5,12}', suffix) and name == dep['name'] + '-' + suffix
            and meta['namespace'] == dep['namespace'] and not meta.get('deletionTimestamp')
            and len(refs) == 1 and refs[0].get('controller') is True and refs[0].get('kind') == 'Deployment'
            and refs[0]['name'] == dep['name'] and refs[0]['uid'] == dep['uid']
            and status.get('observedGeneration') == meta['generation']
            and not status.get('readyReplicas') and not status.get('availableReplicas')
            and not status.get('terminatingReplicas')
            and spec['template'] == expected and deployment['spec']['template'] != template,
            'unverified historical replica')
    for pod in pods:
        require(not any(ref.get('uid') == meta['uid'] for ref in pod['metadata'].get('ownerReferences', [])),
                'history still owns a pod')
    return True
