"""从 Git 和离线依赖重建当前服务及各自的回退程序。只在临时目录验证，不连接集群。"""

import argparse
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / 'operations')]
from local.isolated import review_environment
from local.scratch import temporary
from releases import build
from r71 import versions
from r72 import hardware


def backend_programs(name):
    """Consecutive releases may change the other service. Check both rollback binaries."""
    live = versions.CURRENT.binary(name)
    yield versions.CURRENT_STEP, name, live, False
    for previous, _, _ in reversed(versions.MAINTENANCE_PATHS):
        rollback = versions.STATES[previous].binary(name)
        if rollback.digest != live.digest:
            yield previous, name, rollback, False
            return
    raise ValueError('未找到上一版程序 ' + name)


def programs():
    for name in ('lab-policy', 'lab-runtime'):
        yield from backend_programs(name)
    for label, source, digest, collector in (
        ('reader', hardware.READER_SOURCE, hardware.READER, False),
        ('previous-reader', hardware.PREVIOUS_READER_SOURCE, hardware.PREVIOUS_READER, False),
        ('collector', hardware.SENSOR_SOURCE, hardware.SENSOR, True),
    ):
        yield label, 'lab-resources', versions.Version(source, digest), collector


def verify(env):
    plan = list(programs())
    for revision in sorted({pin.source for _, _, pin, _ in plan}):
        result = subprocess.run(
            ['git', 'merge-base', '--is-ancestor', revision, 'HEAD'], cwd=build.root,
            env=env, stderr=subprocess.DEVNULL, timeout=30,
        )
        if result.returncode:
            raise RuntimeError(f'缺少发布历史 {revision[:12]}，请核对仓库、分支和克隆深度')
    for label, app, pin, collector in plan:
        print('Rebuilding', label, app, pin.source[:12], flush=True)
        build.compile_program(app, pin.source, expected=pin.digest, collector=collector, env=env)
        print('PASS', pin.digest, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    os.umask(0o077)
    try:
        with temporary('verify-services-') as work:
            verify(review_environment(work))
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f'离线重建中止。{error}\n')
    print('PASS 服务程序与版本清单一致，未更新本地发布文件或集群。')


if __name__ == '__main__':
    main()
