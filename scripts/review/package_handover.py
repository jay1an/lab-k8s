"""从当前提交通过的完整离线验收生成交接包。只写一个新的 ZIP。"""

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent / 'operations')]

from check import ALL_GROUPS
from handbook import sources
from handbook.render import render
from local.committed import CHECK_FLAGS
import package_access

INPUTS = (
    'scripts/review/handbook', 'scripts/review/package_handover.py', 'scripts/review/check.py',
    'scripts/review/local', 'scripts/operations/package_access.py', 'scripts/operations/r71/versions.py',
    'scripts/operations/lab_health', 'scripts/operations/releases',
)


def version():
    if subprocess.check_output(['git', 'status', '--porcelain', '--', *INPUTS], cwd=ROOT):
        raise ValueError('交接工具或相关源文件有未提交变更，请先核对版本')
    return subprocess.check_output(['git', 'rev-parse', '--verify', 'HEAD^{commit}'], cwd=ROOT, text=True).strip()


def archive(files, prefix=''):
    """Write only explicitly assembled files. Never walk a results directory."""
    sums = ''.join(f'{sha256(data).hexdigest()}  {name}\n' for name, data in sorted(files.items()))
    entries = {**files, 'SHA256SUMS': sums.encode()}
    output = BytesIO()
    with ZipFile(output, 'w') as dest:
        for name, data in entries.items():
            info = ZipInfo(prefix + name)
            info.external_attr = 0o100644 << 16
            dest.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(output) as check:
        if len(check.infolist()) != len(entries) or any(check.read(prefix + n) != b for n, b in entries.items()):
            raise ValueError('交接文件回读不一致')
    return output.getvalue()


def build(evidence, wheels, output):
    if output.suffix != '.zip' or os.path.lexists(output):
        raise ValueError('请指定尚不存在的 .zip 文件')
    revision = version()
    flags = ['--' + option for option in CHECK_FLAGS]
    record, date = sources.review(evidence, revision, ALL_GROUPS, flags)
    shots = sources.Screenshots(evidence, revision)
    files = {
        '开发/验收记录.json': (json.dumps(record, ensure_ascii=False, indent=2) + '\n').encode(),
        '开发/lab-review-cp312-linux-amd64.zip': archive(sources.dependencies(wheels), 'review-wheels/'),
    }
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        work = Path(directory)
        client = package_access.package(work)
        files['运维/' + client.name] = client.read_bytes()
        try:
            render(files, work, shots.photo, date, record, client.name)
        except ModuleNotFoundError as exc:
            raise ValueError(f'缺少 {exc.name}，请在独立环境安装 handbook/linux-cp312.lock 中的打包依赖') from exc
        package = archive(files)
        staged = work / 'delivery.zip'
        staged.write_bytes(package)
        if version() != revision:
            raise ValueError('打包期间源码已变更')
        os.link(staged, output)
    print('PASS', revision, output, 'SHA-256', sha256(package).hexdigest())


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', required=True, type=Path, help='--committed --full 的结果目录')
    parser.add_argument('--wheels', required=True, type=Path, help='与 handbook/linux-cp312.lock 匹配的安装包目录')
    parser.add_argument('--output', required=True, type=Path, help='新 ZIP 的路径')
    args = parser.parse_args()
    try:
        build(args.evidence, args.wheels, args.output)
    except (ValueError, OSError, BadZipFile, subprocess.SubprocessError) as error:
        parser.exit(1, f'交接包未生成。{error}\n')
