"""Exercise student endpoints on the same loopback stack as the portal client."""

import subprocess
from uuid import uuid4

from . import sources
from .approvals import partial_approval
from .contract_http import read
from .gpu_history import exercise_history
from .home_receipts import exercise_receipts
from .services import Stack, get
from .revocation import exercise_revocation
from .training import exercise_training


def seed_student_volumes(stack):
    # Only the private database created by local.isolated.postgres is used.
    # No runtime or storage worker is started for this synthetic owner.
    for profile in (sources.SESSION, sources.TRAINER_SESSION):
        assert get(stack.base + '/me', profile)[0] == 200
    owner = sources.TRAINER
    statement = f"""
        INSERT INTO workspace_bindings (
            workspace_id,coder_user_id,template_id,template_version_id,namespace,pool_id,
            cpu_millicores,memory_bytes,gpu_standard,gpu_premium,scratch_bytes,
            reservation_id,build_id,registered_at,spec_revision
        ) VALUES ('{sources.TRAINER_WS}','{owner}','{uuid4()}','{sources.TEMPLATE_VERSION}',
            'coder-u-{owner}','cpu',2000,4294967296,0,0,0,'{uuid4()}','{sources.BUILD}',now(),1);
        UPDATE budgets SET gpu_standard=2 WHERE coder_user_id='{owner}';
        UPDATE homes SET status='READY',initialized=true,hard_limit_bytes=10737418240,
            uid=33001,gid=33001,enforce='longhorn',backend_kind='longhorn',
            volume_name='pvc-{uuid4()}',namespace='coder-u-{owner}',claim='home-{owner.replace('-', '')}',
            storage_class='lab-home-longhorn',csi_driver='driver.longhorn.io'
        WHERE coder_user_id='{owner}';
    """
    apply_fixture(stack, statement)


def apply_fixture(stack, statement):
    # stack.database comes from this test's temporary PostgreSQL instance.
    db = stack.database
    subprocess.run(
        ['psql', '-Xq', db['LAB_POLICY_TEST_DSN'], '-v', 'ON_ERROR_STOP=1'],
        input=statement,
        env=db,
        text=True,
        check=True,
        timeout=10,
    )


def exercise_extensions(stack: Stack):
    member = sources.SESSION
    admin = sources.ADMIN_SESSION
    student = sources.TRAINER_SESSION
    usage = f'/workspaces/{sources.TRAINER_WS}/usage'
    assert get(stack.base + usage, student)[0] == 404
    seed_student_volumes(stack)
    exercise_receipts(stack.database)
    exercise_history(stack.database)
    assert get(stack.base + usage, member)[0] == 404
    runtime = read(stack, student, usage, 'storage', '/workspaces/{workspace_id}/usage')
    assert runtime['spec']['cpu_millicores'] == 2000
    (workspace,) = read(stack, student, '/workspaces', 'resources')['items']
    assert (
        workspace['spec'] == runtime['spec']
        and workspace['template_version_id'] == sources.TEMPLATE_VERSION
    )
    assert read(stack, student, '/me/home', 'public')['quota']['enforce'] == 'longhorn'
    groups = {
        'public': [
            '/meta',
            '/me',
            '/me/usage',
            '/me/grants',
            '/me/home',
            '/pools',
            '/requests',
            '/admin/requests',
            '/admin/grants',
            '/admin/users',
            '/admin/audit',
        ],
        'storage': [
            '/me/ssd',
            '/me/ssd/sync-settings',
            '/me/storage-access',
            '/me/home/backup-settings',
            '/me/home/backups',
            '/me/gpu-authorizations',
            '/admin/ssd/tasks',
            '/admin/exchange',
        ],
        'resources': ['/workspaces', '/resources/snapshot'],
        'members': ['/admin/members', '/admin/resource-templates'],
        'credits': ['/me/gpu-credits', '/admin/gpu-credits', '/admin/gpu-activity', '/admin/gpu-history'],
        'environments': [
            '/workspace-images',
            '/gpu-types',
            '/environments',
            '/image-requests',
            '/admin/image-requests',
            '/admin/environments',
        ],
        'images': ['/personal-images/capabilities'],
    }
    for group, paths in groups.items():
        for path in paths:
            read(stack, admin if path.startswith('/admin/') else member, path, group)
    for path, group in [
        ('/admin/users/{coder_user_id}', 'public'),
        ('/admin/users/{coder_user_id}/home', 'public'),
        ('/admin/users/{coder_user_id}/ssd', 'storage'),
        ('/admin/users/{coder_user_id}/onboarding', 'members'),
        ('/admin/users/{coder_user_id}/gpu-credits', 'credits'),
    ]:
        read(stack, admin, path.format(coder_user_id=sources.OWNER), group, path)
    print(f'PASS member and administrator responses from all {len(groups)} portal contracts', flush=True)

    exercise_training(stack)
    # The learner now needs approval and has no tasks in flight.
    apply_fixture(stack, f"UPDATE budgets SET gpu_standard=0 WHERE coder_user_id='{sources.TRAINER}'")
    exercise_revocation(stack, partial_approval(stack))
