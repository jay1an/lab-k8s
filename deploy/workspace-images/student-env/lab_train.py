#!/usr/bin/env python3
"""Print a portal link for reviewing a training job. Never run project code or submit a request."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import sys
import unicodedata

URL = 'https://coder.lab.apple1ab.site/lab/training/new#train='
EXCHANGE = Path('/exchange')
PRIVATE = re.compile(r'(?:^|[-_.])(?:password|passwd|token|secret|api[-_]?key|access[-_]?key|private[-_]?key)(?:$|[=:])', re.I)


def valid_text(value):
    return not any(unicodedata.category(c) in ('Cc', 'Cs') for c in value)


def relative(root, name, label, *, file=False):
    candidate = Path(name).expanduser()
    path = candidate if candidate.is_absolute() else root / candidate
    try:
        rel = path.relative_to(root)
    except ValueError:
        raise ValueError(label + '超出可用目录。') from None
    if (not rel.parts or len(rel.parts) > 12 or rel.parts[0].casefold() == 'labruns'
            or not valid_text(str(rel)) or len(os.fsencode(rel)) > 384
            or any(p[0] in '.-~' or p != p.strip() or ':' in p or '\\' in p or len(os.fsencode(p)) > 160
                   for p in rel.parts)):
        raise ValueError(label + '路径无效。请在个人盘或“我的实验文件”的项目文件夹中运行。')
    if not (path.is_file() if file else path.is_dir()) or path.resolve(strict=True) != path:
        raise ValueError(label + '不存在或包含符号链接。')
    return rel.as_posix()


def drive_path(home, name, label):
    # Keep the original CLI convention: a relative --input is rooted at Home.
    path = Path(name).expanduser()
    if EXCHANGE in path.parents or path == EXCHANGE:
        return relative(EXCHANGE, path, label), 'exchange'
    return relative(home, path, label), None


def build(args):
    home, project = Path.home().resolve(strict=True), Path.cwd()
    folder, project_source = drive_path(home, project, '项目目录')
    command = args.command
    if command[:1] == ['--']:
        command = command[1:]
    if command[:1] in (['python'], ['python3']):
        command = command[1:]
    if not command or not command[0].endswith('.py'):
        raise ValueError('请指定 Python 脚本，例如 lab train python train.py --epochs 20。')
    script = relative(project, command[0], '脚本', file=True)
    values = command[1:]
    if any(PRIVATE.search(value) or re.search(r'(?i)(?:https?|s3)://[^/]*@', value) for value in values):
        raise ValueError('请移除命令中的密码、令牌或密钥。')
    if (len(values) > 64 or any(not valid_text(v) or len(os.fsencode(v)) > 512 for v in values)
            or sum(len(os.fsencode(v)) for v in values) > 4096):
        raise ValueError('参数过多、过长或包含控制字符。')
    if not 1 <= args.minutes <= 1440 or not 1 <= args.cpu <= 8 or not 2 <= args.memory <= 32:
        raise ValueError('请使用 1–1440 分钟、1–8 核 CPU 和 2–32 GiB 内存。')
    use_requirements = args.requirements
    if use_requirements is None:
        use_requirements = (project / 'requirements.txt').is_file()
    if use_requirements:
        relative(project, 'requirements.txt', 'requirements.txt', file=True)
    spec = dict(project=folder, script=script, args=values, requirements=use_requirements,
                minutes=args.minutes, cpu=args.cpu, memory_gib=args.memory)
    if project_source:
        spec['project_source'] = project_source
    if args.input:
        data, input_source = drive_path(home, args.input, '数据目录')
        if input_source == project_source and data.startswith(folder + '/'):
            entry = folder + '/' + script
            if entry == data or entry.startswith(data + '/'):
                raise ValueError('运行脚本在只读数据目录内，请将脚本放在数据目录外。')
        spec['input'] = data
        if input_source:
            spec['input_source'] = input_source
    data = json.dumps(spec, ensure_ascii=False, separators=(',', ':')).encode()
    link = URL + base64.urlsafe_b64encode(data).decode().rstrip('=')
    if len(link.split('#', 1)[1]) + 1 > 14000:
        raise ValueError('参数编码后过长，请减少命令参数。')
    return link


def main(argv):
    parser = argparse.ArgumentParser(prog='lab', allow_abbrev=False, description='在实验室门户确认 GPU 任务。')
    sub = parser.add_subparsers(required=True)
    p = sub.add_parser('train', allow_abbrev=False, help='从当前项目创建训练任务',
                       usage='lab train [选项] python train.py [脚本参数]',
                       description='选项写在 python 前。命令参数会出现在确认链接中，请勿填写凭据。')
    p.add_argument('--minutes', type=int, default=60, help='最长运行分钟数（默认 60）')
    p.add_argument('--cpu', type=int, default=1, help='CPU 核数（默认 1）')
    p.add_argument('--memory', '--memory-gib', dest='memory', type=int, default=2, help='内存 GiB（默认 2）')
    p.add_argument('--input', help='只读挂载到 /input。可填个人盘相对目录或 /exchange/ 下的完整目录')
    flags = p.add_mutually_exclusive_group()
    flags.add_argument('--requirements', action='store_true', default=None, help='安装项目 requirements.txt（检测到时默认启用）')
    flags.add_argument('--no-requirements', action='store_false', dest='requirements', help='跳过安装')
    p.add_argument('command', nargs=argparse.REMAINDER, help='Python 脚本和参数')
    args = parser.parse_args(argv)
    try:
        link = build(args)
    except (RuntimeError, OSError, ValueError) as exc:
        p.error(str(exc) if isinstance(exc, ValueError) else '无法读取项目，请检查目录和文件权限。')
    if sys.stdout.isatty():
        print('打开链接，确认后提交 GPU 任务')
    print(link)


if __name__ == '__main__':
    main(sys.argv[1:])
