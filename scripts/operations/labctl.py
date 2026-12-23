#!/usr/bin/env python3
"""实验室算力平台只读巡检。无需安装 Python 依赖。"""
import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lab_health import CURRENT, PORTAL, PORTAL_REVISION
from lab_health.cluster import cluster
from lab_health.edge import access
from lab_health.local import local
from r71.versions import CATALOG, CLOUD_PAPERS, CLOUD_PICKER, TEMPLATES


def versions():
    return {
        'portal': {'commit': PORTAL_REVISION, 'release': PORTAL},
        'policy': asdict(CURRENT.api),
        'runtime': asdict(CURRENT.controller),
        'catalog': CATALOG,
        'templates': TEMPLATES,
        'cloud_apps': {'portal_link': CLOUD_PICKER, 'lab_papers': CLOUD_PAPERS},
    }


def output(items, machine):
    counts = {name: sum(r.status == name for r in items) for name in ('ok', 'warn', 'fail')}
    status = 'fail' if counts['fail'] else 'warn' if counts['warn'] else 'ok'
    if machine:
        print(json.dumps(dict(version=1, time=datetime.now(timezone.utc).isoformat(), status=status,
                              counts=counts, results=[asdict(r) for r in items]), ensure_ascii=False))
    else:
        badge = {'ok': '通过', 'warn': '留意', 'fail': '异常'}
        for row in sorted(items, key=lambda r: ('fail', 'warn', 'ok').index(r.status)):
            print(f'[{badge[row.status]}] {row.label}  {row.detail}')
        print(f"\n{counts['ok']} 项通过，{counts['warn']} 项留意，{counts['fail']} 项异常")
    return {'ok': 0, 'warn': 1, 'fail': 2}[status]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['doctor', 'access', 'versions'],
                        help='doctor 在 01 上执行完整检查，access 仅验证客户端入口，versions 打印当前代码对应的目标版本')
    parser.add_argument('--json', action='store_true', help='输出便于比较的 JSON')
    args = parser.parse_args()
    if args.mode == 'versions':
        print(json.dumps(versions(), ensure_ascii=False, indent=None if args.json else 2))
        return 0
    report = list(access())
    if args.mode == 'doctor':
        report.extend(cluster())
        report.extend(local())
    return output(report, args.json)


if __name__ == '__main__':
    sys.exit(main())
