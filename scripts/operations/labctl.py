#!/usr/bin/env python3
"""实验室算力平台只读巡检。无需安装 Python 依赖。"""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lab_health.cluster import cluster
from lab_health.edge import PORTAL, PORTAL_REVISION, access
from lab_health.local import local
from lab_health.report import output
from lab_health.personal import release as personal_release
from r72 import hardware
from r71.versions import CURRENT, CURRENT_STEP, CATALOG, CLOUD_APPS, STUDENT_OPERATOR, TEMPLATES


def versions():
    return {
        'backend': CURRENT_STEP,
        'portal': {'commit': PORTAL_REVISION, 'release': PORTAL},
        'policy': asdict(CURRENT.api),
        'runtime': asdict(CURRENT.controller),
        'student_operator': {'commit': STUDENT_OPERATOR},
        'personal_dav': personal_release(),
        'projects_dav': personal_release(projects_only=True),
        'gpu_telemetry': {'source': hardware.REVISION, 'collector': hardware.SENSOR, 'reader': hardware.READER},
        'catalog': CATALOG,
        'templates': TEMPLATES,
        'cloud_apps': CLOUD_APPS.copy(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['doctor', 'dav', 'access', 'control', 'traffic', 'versions'],
                        help='doctor 在 01 上巡检，dav 从网盘核验证书，access 验证客户端入口，control 汇总控制面和 etcd 延迟，traffic 查看工作区流量，versions 打印目标版本')
    parser.add_argument('--json', action='store_true', help='输出便于比较的 JSON')
    parser.add_argument('--disk', action='store_true', help='仅在 01 将控制面慢同步时间与磁盘采样对照')
    parser.add_argument('--sample', type=int, metavar='秒数',
                        help='仅用于 control，在 01 间隔 10 至 600 秒读取两次 API 与 etcd 计数')
    args = parser.parse_args()
    if args.sample is not None and (args.mode != 'control' or not 10 <= args.sample <= 600):
        parser.error('--sample 只用于 control，秒数须在 10 至 600 之间')
    if args.disk and args.mode != 'control':
        parser.error('--disk 只用于 control')
    if args.mode == 'dav':
        from lab_health.dav import verify_live
        return output(list(verify_live()), args.json)
    if args.mode == 'traffic':
        from r75.traffic import report
        return report(args.json)
    if args.mode == 'versions':
        print(json.dumps(versions(), ensure_ascii=False, indent=None if args.json else 2))
        return 0
    if args.mode == 'control':
        return output(list(cluster(control_only=True, disk=args.disk, sample=args.sample)), args.json)
    report = list(access())
    if args.mode == 'doctor':
        report.extend(cluster())
        report.extend(local())
    return output(report, args.json)


if __name__ == '__main__':
    sys.exit(main())
