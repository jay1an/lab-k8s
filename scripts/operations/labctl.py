#!/usr/bin/env python3
"""实验室算力平台只读巡检。无需安装 Python 依赖。"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lab_health.cluster import cluster
from lab_health.edge import access
from lab_health.local import local
from lab_health.report import formats, output, write_line
from lab_health.release_info import markdown, versions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['doctor', 'dav', 'access', 'control', 'traffic', 'versions'],
                        help='doctor 在 01 上巡检，dav 从网盘核验证书，access 验证客户端入口，control 汇总控制面和 etcd 延迟，traffic 查看工作区流量，versions 打印目标版本')
    formats(parser).add_argument('--markdown', action='store_true', help='仅用于 versions，输出当前验收报告的版本表')
    parser.add_argument('--disk', action='store_true', help='在 01 对照磁盘历史记录，配合 --sample 逐秒查看 etcd 所在盘与构建盘')
    parser.add_argument('--student-cache', action='store_true',
                        help='仅用于 control，逐个学生空间统计网盘程序副本和合计内容上界')
    parser.add_argument('--sample', type=int, metavar='秒数',
                        help='仅用于 control，在 01 间隔 10 至 600 秒读取两次 API 与 etcd 计数')
    args = parser.parse_args()
    if args.brief and args.mode in ('versions', 'traffic'):
        parser.error('--brief 只用于 doctor、access、dav、control')
    if args.sample is not None and (args.mode != 'control' or not 10 <= args.sample <= 600):
        parser.error('--sample 只用于 control，秒数须在 10 至 600 之间')
    if args.disk and args.mode != 'control':
        parser.error('--disk 只用于 control')
    if args.student_cache and args.mode != 'control':
        parser.error('--student-cache 只用于 control')
    if args.markdown and args.mode != 'versions':
        parser.error('--markdown 只用于 versions')
    if args.mode == 'dav':
        from lab_health.dav import verify_live
        return output(verify_live(), args.json, brief=args.brief)
    if args.mode == 'traffic':
        from r75.traffic import report
        return report(args.json, write_line)
    if args.mode == 'versions':
        pins = versions()
        write_line(markdown(pins) if args.markdown else json.dumps(pins, ensure_ascii=False, indent=None if args.json else 2))
        return 0
    if args.mode == 'control':
        checks = cluster(control_only=True, disk=args.disk, sample=args.sample, student_cache=args.student_cache)
        return output(checks, args.json, brief=args.brief)
    report = list(access())
    if args.mode == 'doctor':
        report.extend(cluster())
        report.extend(local())
    return output(report, args.json, brief=args.brief)


if __name__ == '__main__':
    sys.exit(main())
