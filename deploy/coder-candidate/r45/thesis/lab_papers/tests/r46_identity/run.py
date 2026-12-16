#!/usr/bin/env python3
import io, json, os, shutil, subprocess, sys, tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = Path(sys.argv[1]).resolve()
REVIEW = Path(sys.argv[2]).resolve()
CENTRAL = Path('/home/jay1an/coder/development')
sys.path.insert(0, str(CENTRAL / 'deploy/platform/nextcloud/library'))
from integration_test import Case

BASELINE = 'd8d6d7ca'
CENTRAL_APP = CENTRAL / 'deploy/coder-candidate/r45/thesis/lab_papers'
USERS = {
    's1': ('张伟', ['lab-students']),
    's2': ('张伟', ['lab-students']),
    's3': ('李娜', ['lab-students']),
    't1': ('王老师', ['lab-teachers']),
    't2': ('李老师', ['lab-teachers']),
    't3': ('赵老师', ['lab-teachers']),
    'dual': ('双角色', ['lab-students', 'lab-teachers']),
    'archive-admin': ('档案管理员', ['lab-papers-admins']),
    'library-admin': ('资料库管理员', ['lab-library-admins']),
    'platform-admin': ('平台管理员', ['lab-platform-admins']),
    'unbound': ('未绑定学生', ['lab-students']),
    'plain': ('普通成员', []),
    'nameless': ('nameless', ['lab-students']),
    'inactive': ('停用学生', ['lab-students']),
    'reuse': ('可复用账号', ['lab-students']),
}

def must(args, **kw):
    r = subprocess.run(args, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"command failed: {args[:3]} {r.stderr[-500:]}")
    return r

def main():
    case = Case(REVIEW)
    try:
        case.setup()
        app = case.instance / 'nextcloud/apps/lab_papers'
        shutil.rmtree(app, ignore_errors=True)
        base = case.root / 'baseline'
        base.mkdir()
        archived = subprocess.run(['git', '-C', str(CENTRAL), 'archive', BASELINE,
                                   'deploy/coder-candidate/r45/thesis/lab_papers'],
                                  capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(archived)) as tf:
            tf.extractall(base, filter='data')
        shutil.copytree(base / 'deploy/coder-candidate/r45/thesis/lab_papers', app)
        shutil.copytree(APP / 'lib/Identity', app / 'lib/Identity', dirs_exist_ok=True)
        case.occ('app:enable', 'lab_papers')
        for gid in ('lab-teachers', 'lab-library-admins', 'lab-platform-admins', 'lab-papers-admins'):
            case.occ('group:add', gid)
        for uid, (display, groups) in USERS.items():
            env = dict(os.environ, OC_PASS='R46-Temp-' + uid + '-9x')
            args = [str(case.instance / 'php'), str(case.instance / 'nextcloud/occ'), 'user:add',
                    '--password-from-env', '--display-name', display, uid]
            must(args, cwd=case.instance, env=env)
            for gid in groups:
                case.occ('group:adduser', gid, uid)
        # local accounts emulate OIDC users whose display name is not user-editable
        case.occ('config:system:set', 'allow_user_to_change_display_name', '--value=false', '--type=boolean')
        for key, value in (('student_group', 'lab-students'), ('teacher_group', 'lab-teachers'),
                           ('admin_group', 'lab-papers-admins'), ('provider_id', '1')):
            case.occ('config:app:set', 'lab_papers', key, '--value=' + value)
        shutil.copy(HERE / 'test_identity.php', case.instance / 'nextcloud' / 'test_r46_identity.php')
        result = subprocess.run([str(case.instance / 'php'), 'test_r46_identity.php'],
                                cwd=case.instance / 'nextcloud', capture_output=True, text=True)
        print(result.stdout, end='')
        print(result.stderr, end='', file=sys.stderr)
        if result.returncode != 0:
            raise SystemExit(result.returncode)
    finally:
        case.cleanup()

if __name__ == '__main__':
    main()
