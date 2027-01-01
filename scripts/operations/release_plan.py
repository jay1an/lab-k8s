"""离线查看后端相邻版本，或从已提交的服务源码生成下一行发布记录。"""

import argparse
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from releases import build, catalog, graph


def neighbors(start):
    """Only show directly reachable states. Do not infer rollback from numbering."""
    if start not in graph.STATES:
        raise ValueError('找不到这个版本')
    for before, after in sorted(graph.FORWARD):
        if start not in (before, after):
            continue
        next_step = after if before == start else before
        app = graph.transition(start, next_step)
        left, right = graph.STATES[start], graph.STATES[next_step]
        if left.binary(app) == right.binary(app):
            detail = '配置开关'
        else:
            detail = right.binary(app).digest[:12]
        schema = f'  资源表 {right.resource_schema:04d}' if right.resource_templates else ''
        yield f'{start} → {next_step}  {app}  {detail}{schema}'


def candidate(name, app, revision):
    """Generate one reviewable CSV record. Never edit the catalogue or deployment cache."""
    if revision == 'HEAD':
        revision = subprocess.check_output(
            ['git', 'rev-parse', '--verify', 'HEAD^{commit}'], cwd=build.root, text=True, timeout=15
        ).strip()
    catalog.validate_identity(name, app)
    build.validate_source(app, revision)
    if name in graph.STATES:
        raise ValueError('已有同名发布记录')
    if subprocess.run(
        ['git', 'merge-base', '--is-ancestor', revision, 'HEAD'], cwd=build.root, timeout=15
    ).returncode:
        raise ValueError('当前提交历史不包含目标源码')
    digest = sha256(build.compile_program(app, revision)).hexdigest()
    record = catalog.Step(name, app, catalog.Version(revision, digest))
    graph.maintenance_path(graph.STATES, graph.CURRENT_STEP, [record])
    return ','.join((name, app, revision, digest))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest='action', required=True)
    show = sub.add_parser('neighbors', help='列出清单版本允许的相邻操作，不查询集群')
    show.add_argument('step', nargs='?', default=graph.CURRENT_STEP)
    prepare = sub.add_parser('candidate', help='离线编译并输出一条候选记录，不改清单')
    prepare.add_argument('step')
    prepare.add_argument('service', choices=(catalog.POLICY, catalog.RUNTIME))
    prepare.add_argument('revision', help='完整的 Git 提交编号或 HEAD')
    args = parser.parse_args()
    try:
        if args.action == 'neighbors':
            print(*neighbors(args.step), sep='\n')
        else:
            print(candidate(args.step, args.service, args.revision))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, f'无法生成发布计划。{exc}\n')


if __name__ == '__main__':
    main()
