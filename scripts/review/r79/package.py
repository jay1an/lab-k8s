"""Rebuild the committed student operator and test it away from the control node.

Uses Git history, the local Go toolchain and cached Go dependencies at build
time. The release itself is checked without any of those, or a kubeconfig.
"""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from r71 import versions
from r79 import worker_package as package


def source(pinned):
    git = dict(cwd=package.ROOT, text=True, timeout=30, stderr=subprocess.DEVNULL)
    try:
        head = subprocess.check_output(['git', 'rev-parse', '--verify', 'HEAD^{commit}'], **git).strip()
    except (subprocess.SubprocessError, FileNotFoundError) as exc:
        raise RuntimeError('需要 Git 仓库和已提交的 HEAD，不能使用解压后的源码目录') from exc
    if not pinned:
        return head, None
    revision, manifest = versions.STUDENT_OPERATOR, versions.STUDENT_INVENTORY
    package.require(
        package.REVISION.fullmatch(revision) and package.DIGEST.fullmatch(manifest),
        '请先核对账号后台的版本清单',
    )
    result = subprocess.run(['git', 'merge-base', '--is-ancestor', revision, head], **git)
    package.require(result.returncode == 0, '当前提交不含账号后台的发布历史，请核对分支和克隆深度')
    return revision, manifest


def verify(revision, expected=None):
    artifacts = package.materialize(revision)
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder) / 'maintainer-b'
        home.mkdir(mode=0o700)
        parent = home / 'project' / 'target' / 'r79-operator' / 'releases'
        parent.mkdir(mode=0o700, parents=True)
        root = parent / revision
        checksum = package.assemble(root, artifacts)
        if expected is not None:
            package.require(checksum == expected, '重建结果与账号后台发布清单不符，未运行后台入口')
        package.validate(root, checksum)
        clean = dict(
            HOME=str(home),
            USER=home.name,
            LOGNAME=home.name,
            PATH=str(home / 'empty'),
            LANG='C.UTF-8',
            KUBECONFIG=os.devnull,
        )
        for script, args in [(package.LAUNCH, ['--help']), (package.WORKER, ['--offline'])]:
            report = subprocess.check_output(
                [sys.executable, '-IBu', root / script, *args], cwd=home, env=clean, text=True, timeout=90
            )
            if script == package.WORKER:
                package.require('PASS packaged' in report, 'worker did not check the package')
                print(report.strip())
        package.validate(root, checksum)
        print('PASS operator package', revision[:12], len(artifacts), 'files', checksum)


if __name__ == '__main__':
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--pinned', action='store_true', help='重建版本清单中的账号服务并核对已发布摘要')
    options = cli.parse_args()
    try:
        revision, expected = source(options.pinned)
        print('Published inventory' if expected is not None else 'Current commit', revision, flush=True)
        verify(revision, expected)
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        cli.exit(1, f'账号服务离线检查中止。{error}\n')
