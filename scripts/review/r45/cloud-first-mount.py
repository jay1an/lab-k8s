"""Exercise provisioning in a fresh disposable Nextcloud instance, including failed configuration."""
import json
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path.cwd() / 'deploy/platform/nextcloud/library'))
import provision
from integration_test import Case, DEFAULT_REVIEW


def main():
    case = Case(DEFAULT_REVIEW)
    try:
        occ_real = case.occ

        def skip_existing(command, *args):
            if command != 'files_external:create':
                return occ_real(command, *args)

        with patch.object(case, 'occ', skip_existing):
            case.setup()
        assert not json.loads(case.occ('files_external:list', '--output=json').stdout)
        case.occ('group:removeuser', 'lab-students', 'student2')
        occ = [str(case.instance/'php'), str(case.instance/'nextcloud/occ')]
        runner = provision.Provision(dict(
            data_root=str(case.instance/'data'), nas_mount=str(case.nas),
            sources={lib: str(case.nas/lib) for lib in ['datasets', 'models']},
            occ=occ, submit_members_command=occ+['group:list', '--output=json'],
            submit_group='lab-students', state_file=str(case.root/'state.json')))
        checked = provision.checked

        def interrupt(args, *a, **kw):
            if 'files_external:option' in args and 'readonly' in args:
                raise RuntimeError('QA interruption')
            return checked(args, *a, **kw)

        def read(student):
            return case.get('student'+student, 'Tmp-Student'+student+'-9x',
                            '/remote.php/dav/files/student'+student+'/datasets/existing.txt')[0]

        with patch.object(provision.os, 'geteuid', return_value=0), patch.object(provision.os, 'chown'):
            with patch.object(provision, 'checked', interrupt):
                try:
                    runner.apply()
                except RuntimeError as e:
                    if str(e) != 'QA interruption':
                        raise
            interrupted = [read('1'), read('2')]
            print('Interrupted GET member/nonmember', interrupted, flush=True)
            runner.apply()
            final = [read('1'), read('2')]
            print('After retry GET member/nonmember', final, flush=True)
            try:
                runner.rollback(case.root/'state.json')
                rolled_back = not runner.mounts()
            except RuntimeError as exc:
                print('Rollback failed:', str(exc)[:120], flush=True)
                rolled_back = False
            print('New mounts rolled back:', rolled_back, flush=True)
            assert rolled_back
            assert all(status in (403, 404) for status in interrupted)
            assert final[0] == 200 and final[1] in (403, 404)
    finally:
        case.cleanup()


if __name__ == '__main__':
    main()
