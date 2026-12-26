"""GPU dispatch access is granted to Runtime only, never to a student pod."""

import sys

from student_control import LAB, OPS, check, get
from student_identity import namespace
from student_objects import delete_checked

sys.path.insert(0, str(OPS))
import training_scope as scope


def verify_namespace(job):
    labels = namespace(job.owner)['metadata']['labels']
    check(
        labels.get('pod-security.kubernetes.io/enforce') == 'restricted'
        and labels.get(LAB + 'suspended') != 'true',
        'permission',
    )


def install(job):
    check(
        job.task['enrolled'] and job.task['home_ready'] and job.task['active'] and job.training,
        'permission',
    )
    verify_namespace(job)
    job.report('renew')
    scope.install(job.owner, True)
    scope.install(job.owner, False)
    scope.install(job.owner, False, verify=True)
    job.observed['training'] = True


def withdraw(job):
    # The role alone carries no grant. Leave the CA and network restrictions
    # in place for reuse. Never touch another user's binding or a shared role.
    if job.owner and job.task['enrolled'] and namespace(job.owner, optional=True):
        row = get('rolebinding', scope.TAG, job.ns, optional=True)
        if row:
            (expected,) = [v for v in scope.objects(job.owner) if v['kind'] == 'RoleBinding']
            metadata = row['metadata']
            check(
                all(row[k] == expected[k] for k in ('roleRef', 'subjects'))
                and metadata['labels'] == expected['metadata']['labels']
                and metadata['namespace'] == job.ns
                and metadata['name'] == scope.TAG,
                'changed',
            )
            job.report('renew')
            delete_checked(metadata, 'apis/rbac.authorization.k8s.io/v1', 'rolebindings')
            check(not get('rolebinding', scope.TAG, job.ns, optional=True), 'training', retry=True)
    job.observed['training'] = False
