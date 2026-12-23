"""Exercise the real Library app in a disposable Nextcloud, including the publisher."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading

ROOT = Path(__file__).resolve().parents[3]
LIB = ROOT/'deploy/platform/nextcloud/library'
sys.path.insert(0, str(LIB))
import app_integration_test as app


def main():
    os.umask(0o077)
    case = app.Case(str(ROOT/'target/review-r45.Q8MXYK2w'))
    out = ROOT/'target/r59/library'
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        case.setup()
        assert case.base.startswith('http://127.0.0.1:')
        (case.nas/'.staging').mkdir()
        shutil.copytree(LIB/'app', case.instance/'nextcloud/apps/lab_library')
        case.occ('app:enable', 'lab_library')
        case.occ('app:disable', 'firstrunwizard')
        stage = case.root/'app-staging'
        for sub in ['files', 'jobs', 'chunks']:
            (stage/sub).mkdir(parents=True)
        for key, value in dict(staging_root=str(stage), student_group='lab-students', chunk_size='5242880').items():
            case.occ('config:app:set','lab_library',key,'--value='+value)
        session, _ = app.login(case, 'student1', 'Tmp-Student1-9x')
        folder = case.root/'测试集 #1'
        for directory in ['train', 'val', '.private']:
            (folder/directory).mkdir(parents=True)
            (folder/directory/'标签.txt').write_text(directory)
        (folder/'readme').write_text('published')
        (folder/'empty').touch()
        (case.nas/'datasets'/'example').mkdir()
        (case.nas/'models'/'new').mkdir()
        (case.nas/'datasets'/'example'/'示例.csv').write_text('A,B')
        (case.nas/'datasets'/'sample.txt').write_text('old')
        case.occ('files:scan', '--all')
        payload = dict(cookies=[dict(url=case.base, name=k, value=v) for k,v in session.cookies.items()],
                       root=str(folder), out=str(out), base=case.base)
        with subprocess.Popen(['node', Path(__file__).with_suffix('.cjs')], cwd=ROOT, text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            watchdog = threading.Timer(185, proc.kill)
            watchdog.start()
            try:
                print(json.dumps(payload), file=proc.stdin, flush=True)
                for line in proc.stdout:
                    if line.strip() == 'PUBLISH':
                        app.run_publisher(case, stage)
                        states = [json.loads(p.read_text())['status'] for p in (stage/'jobs').glob('*.json')]
                        print('Publication check', sorted(states), flush=True)
                        print('DONE', file=proc.stdin, flush=True)
                    else:
                        print(line,end='',flush=True)
                if proc.wait() != 0:
                    raise RuntimeError('isolated Chromium flow failed')
            finally:
                watchdog.cancel()
                if proc.poll() is None:
                    proc.kill()
        public = case.nas/'datasets'
        assert (public/'sample.txt').read_text() == 'old'
        assert (public/'另存.txt').read_text() == 'new'
        large = public/'批次 & 1'/'v2'/'first.bin'
        assert large.read_bytes() == b'a'*(5242880+3)
        assert (large.parent/'second.txt').read_text() == 'again'
        assert not (public/'example'/'second.txt').exists()
        assert not (public/'example'/'批次 & 1').exists()
        assert (public/'测试集 #1'/'readme').read_text() == 'published'
        for directory in ['train', 'val']:
            assert (public/'测试集 #1'/directory/'标签.txt').read_text() == directory
        assert not (public/'测试集 #1'/'.private').exists()
        assert not (public/'测试集 #1'/'empty').exists()
        assert (public/'after-timeout.txt').read_text() == 'one'
        assert (case.nas/'models'/'new'/'小模型.bin').read_text() == 'model'
        assert (case.nas/'models'/'existing.txt').read_text() == 'old-model\n'
        assert len(list((stage/'jobs').glob('*.json'))) == 8
        assert not list((stage/'files').iterdir()) and not list((stage/'chunks').iterdir())
        print('PASS correct bytes, no overwrite, no duplicate job after lost response, no staging leftovers')
    finally:
        case.cleanup()


if __name__ == '__main__':
    main()
