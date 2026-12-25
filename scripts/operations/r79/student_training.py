"""GPU dispatch access is granted to Runtime only, never to a student pod."""

import json

from student_control import LAB, check, get, kube, uid
from student_identity import namespace


def verify_namespace(job):
    labels = namespace(job.owner)['metadata']['labels']
    check(
        labels.get('pod-security.kubernetes.io/enforce') == 'restricted'
        and labels.get(LAB + 'suspended') != 'true',
        'permission',
    )


def install(job):
    from r58 import scope

    check(
        job.task['enrolled'] and job.task['home_ready'] and job.task['active'] and job.settings['gpus'] > 0,
        'permission',
    )
    verify_namespace(job)
    job.report('renew')
    scope.install(job.owner, True)
    scope.install(job.owner, False)
    scope.install(job.owner, False, verify=True)
    job.observed['training'] = True


def withdraw(job):
    from r58 import scope

    # The role alone carries no grant. Leave the CA and network restrictions
    # in place for reuse. Never touch another user's binding or a shared role.
    if job.owner and job.task['enrolled'] and namespace(job.owner, optional=True):
        row = get('rolebinding', scope.tag, job.ns, optional=True)
        if row:
            (expected,) = [v for v in scope.objects(job.owner) if v['kind'] == 'RoleBinding']
            metadata = row['metadata']
            check(
                all(row[k] == expected[k] for k in ('roleRef', 'subjects'))
                and metadata['labels'] == expected['metadata']['labels']
                and metadata['namespace'] == job.ns
                and metadata['name'] == scope.tag,
                'changed',
            )
            job.report('renew')
            path = '/apis/rbac.authorization.k8s.io/v1/namespaces/' + job.ns + '/rolebindings/' + scope.tag
            options = dict(
                kind='DeleteOptions',
                apiVersion='v1',
                preconditions=dict(uid=uid(metadata['uid']), resourceVersion=metadata['resourceVersion']),
            )
            kube('delete', '--raw=' + path, '-f', '-', data=json.dumps(options).encode())
            check(not get('rolebinding', scope.tag, job.ns, optional=True), 'training', retry=True)
    job.observed['training'] = False
