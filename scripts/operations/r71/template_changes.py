"""Apply one declared transition to a candidate Pod template. No cluster calls."""

from r71.service_state import OWNER_FLAGS, policy, role_mount, runtime, verification_labels
from r71.versions import ENROLL, FLAG, HARDWARE, MANAGED, WEB
from r75 import disk_release
from r77.mounts import member_mount
from r79 import student_access
from release_bundle import require


def toggle(env, key, enable):
    entry = dict(name=key, value='true')
    if enable:
        require(not any(item['name'] == key for item in env), 'duplicate flag')
        env.append(entry)
    else:
        env.remove(entry)


def apply(template, service, left, right, members):
    """The caller has already selected an adjacent edge and made a private copy."""
    env = template['spec']['containers'][0]['env']
    if left.binary(service) == right.binary(service):
        if left.trial != right.trial:
            student_access.sync_mount(template, True, pilot=right.trial, change=True)
            return
        changes = (
            (FLAG, left.enabled, right.enabled),
            (ENROLL, left.enrollment, right.enrollment),
            (HARDWARE, left.hardware, right.hardware),
            (WEB, left.web, right.web),
        )
        (change,) = [(key, after) for key, before, after in changes if before != after]
        toggle(env, *change)
        return

    # Older versions admitted a fixed list. Policy switched to per-account
    # training first, then Runtime stopped filtering dispatch by that list.
    def dynamic(state):
        return state.account_training if service == policy else state.group_controller

    if dynamic(left) != dynamic(right):
        fixed = dict(name=OWNER_FLAGS[service], value=','.join(members))
        if dynamic(right):
            env.remove(fixed)
        else:
            require(not any(item['name'] == fixed['name'] for item in env), 'duplicate owner scope')
            env.append(fixed)

    if service == runtime:
        if left.manages_students != right.manages_students:
            toggle(env, MANAGED, right.manages_students)
        return

    require(service == policy, 'unknown service')
    if left.academic != right.academic:
        role_mount(template, right.academic, change=True)
    if left.gpu_overview != right.gpu_overview:
        verification_labels(template, right.gpu_overview, change=True)
    if left.mounted_disks != right.mounted_disks:
        disk_release.mount(template, right.mounted_disks, change=True)
    if left.members != right.members:
        member_mount(template, right.members, change=True)
    if left.services != right.services or left.trial != right.trial:
        student_access.sync_mount(template, right.services, pilot=right.trial, change=True)
