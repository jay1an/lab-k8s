"""Runs inside an empty workspace environment. Only return public version data."""

import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys


def version(*args, pattern=r'([0-9][\w.+-]*)'):
    if not shutil.which(args[0]):
        return None
    output = subprocess.check_output(args, text=True, timeout=30)
    # A tool's first launch can also log a path, time or configuration.
    match = re.search(pattern, output, re.MULTILINE)
    if not match:
        raise ValueError('missing tool version')
    return match[1]


def versions():
    if not Path(sys.prefix).samefile(os.environ['VIRTUAL_ENV']):
        raise ValueError('workspace environment did not activate')
    packages = {}
    for dist in importlib.metadata.distributions():
        # The first distribution on the workspace's Python path takes precedence.
        name = re.sub(r'[-_.]+', '-', dist.metadata['Name'].lower())
        packages.setdefault(name, dist.version)

    editor = '/opt/code-server/bin/code-server'
    tools = {
        'Python': platform.python_version(),
        'VS Code': version(editor, '--version', pattern=r'with Code ([\d.]+)'),
        'code-server': version(editor, '--version', pattern=r'^([\d.]+) \w+ with Code'),
        'JupyterLab': version('/opt/jupyterlab/bin/python', '-c',
                              'import jupyterlab; print(jupyterlab.__version__)'),
        'Git': version('git', '--version', pattern=r'git version ([\d.]+)'),
        'Node.js': version('node', '--version', pattern=r'^v([\d.]+)'),
        'GCC': version('gcc', '-dumpfullversion'),
        'nvcc': version('nvcc', '--version', pattern=r', V([\d.]+)'),
    }
    if 'torch' in packages:
        import torch

        tools['PyTorch'] = torch.__version__
        tools['CUDA'] = torch.version.cuda
        cudnn = torch.backends.cudnn.version()
        if cudnn:
            base = 10000 if cudnn >= 90000 else 1000
            tools['cuDNN'] = f'{cudnn // base}.{(cudnn % base) // 100}.{cudnn % 100}'
    return {
        'os': platform.freedesktop_os_release()['PRETTY_NAME'],
        'tools': {key: value for key, value in tools.items() if value},
        'packages': dict(sorted(packages.items())),
    }


if __name__ == '__main__':
    print(json.dumps(versions()))
