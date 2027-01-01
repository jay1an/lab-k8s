"""Resolve requirements against the base image and install only isolated wheels."""

import importlib.metadata
import os
import re
import subprocess
import sys
import tempfile

from .paths import D_FLAGS, Reject, child_file, folder, regular

# Only index package names and version specifiers. Paths, flags, URLs,
# environment markers and custom indexes do not belong to a training plan.
PACKAGE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.!+,<>=~* -]{0,255}')
INDEX = 'https://lab-python-index.lab-python-index.svc.cluster.local:8443/simple/'


def framework(name):
    normalized = re.sub(r'[-_.]+', '-', name.lower())
    return normalized in {'torch', 'torchvision', 'torchaudio', 'triton'} or normalized.startswith(
        'nvidia-'
    )


def packages(project):
    try:
        from packaging.requirements import InvalidRequirement, Requirement
    except ImportError:
        # On the pinned training image the minimal /opt/py313 interpreter
        # can have only pip's bundled PEP 508 parser installed.
        from pip._vendor.packaging.requirements import InvalidRequirement, Requirement
    try:
        with child_file(project, 'requirements.txt') as f:
            regular(f.fileno())
            data = f.read(16385)
    except FileNotFoundError:
        raise Reject('requirements_missing') from None
    if len(data) > 16384:
        raise Reject('bad_requirements')
    try:
        lines = data.decode('utf-8-sig').splitlines()
    except UnicodeDecodeError:
        raise Reject('bad_requirements') from None
    requested = {}
    count = 0
    for line_no, text in enumerate(lines, start=1):
        line = text.split('#')[0].strip()
        if not line:
            continue
        count += 1
        try:
            if count > 80 or not PACKAGE.fullmatch(line):
                raise InvalidRequirement()
            requirement = Requirement(line)
        except InvalidRequirement:
            print(f'requirements.txt 第 {line_no} 行格式有误', flush=True)
            raise Reject('bad_requirements') from None
        key = re.sub(r'[-_.]+', '-', requirement.name.lower())
        if key in requested:
            requirement.specifier &= requested[key][1].specifier
        requested[key] = (line_no, requirement)
    wanted = []
    for line_no, requirement in requested.values():
        try:
            installed = importlib.metadata.version(requirement.name)
            if not requirement.specifier or requirement.specifier.contains(installed, prereleases=True):
                continue
        except importlib.metadata.PackageNotFoundError:
            pass
        if framework(requirement.name):
            print(f'requirements.txt 第 {line_no} 行与训练环境冲突', flush=True)
            raise Reject('incompatible_base')
        wanted.append(str(requirement))
    return wanted


def install(project, run, tree):
    wanted = packages(project)
    with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
        if wanted:
            print('正在准备训练依赖', flush=True)
            cmd = [
                sys.executable,
                '-I',
                '-B',
                '-m',
                'pip',
                '--isolated',
                '--disable-pip-version-check',
                'install',
                '--target',
                tmp,
                '--only-binary=:all:',
                '--no-compile',
                '--no-cache-dir',
                '--index-url',
                INDEX,
                '--cert',
                '/etc/lab-index/ca.crt',
                '--retries',
                '1',
                '--timeout',
                '20',
                *wanted,
            ]
            try:
                subprocess.run(cmd, cwd='/tmp', timeout=225, check=True)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                raise Reject('dependency_failed') from None
            # A transitive dependency must not shadow the selected CUDA stack.
            for dist in importlib.metadata.distributions(path=[tmp]):
                if framework(dist.metadata.get('Name', '')):
                    raise Reject('incompatible_base')
        with folder(run, 'packages', True) as dest:
            src = os.open(tmp, D_FLAGS)
            try:
                tree.walk(src, dest, 'packages', True)
            finally:
                os.close(src)
