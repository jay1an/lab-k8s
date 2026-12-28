"""Keep the standard-library checks usable without any optional Python packages."""

from importlib import import_module
from pathlib import Path
import os

REVIEW = Path(__file__).resolve().parents[1]
ROOT = REVIEW.parents[1]

OPS = {'requests': 'requests', 'yaml': 'PyYAML', 'cryptography.x509': 'cryptography', 'jinja2': 'Jinja2'}
API = {'jsonschema': 'jsonschema', 'yaml': 'PyYAML'}
PACKAGES = {
    'ops': OPS,
    'exchange': {'requests': 'requests', 'yaml': 'PyYAML'},
    'runtime': {'packaging.requirements': 'packaging'},
    'http': API,
    'accounts': API,
    'paper-roles': {'requests': 'requests'},
    'nextcloud': {module: OPS[module] for module in ('requests', 'cryptography.x509')},
}


def python_packages(selected, nextcloud=False):
    groups = set(selected)
    if nextcloud:
        groups.add('nextcloud')
    required = {}
    for group in sorted(groups):
        required.update(PACKAGES.get(group, {}))
    missing = []
    for module, name in required.items():
        try:
            import_module(module)
        except (ImportError, OSError):
            missing.append(name)
    if missing:
        file = 'requirements-ops.txt' if required.keys() <= OPS.keys() else 'requirements.txt'
        raise SystemExit(
            '当前 Python 环境缺少或无法加载 ' + '、'.join(sorted(missing))
            + '\n在开发虚拟环境中执行 python -m pip install -r scripts/review/' + file
            + '\n然后用同一解释器运行检查。'
        )


def account_tools():
    """Only local program locations cross the boundary into the isolated login test."""
    cache = ROOT / 'target/review-round6-joint/auth5-inputs/unpacked'
    paths = {
        'LAB_TEST_KEYCLOAK': (cache / 'keycloak-26.8.2', 'bin/kc.sh'),
        'LAB_TEST_JDK': (cache / 'jdk-25.0.5.0.2+1', 'bin/java'),
        'LAB_TEST_CODER': (ROOT.parent / 'snapshot-2026-11-13/server/coder-2.38.7/binaries/coder', ''),
    }
    locations = {}
    for name, (fallback, child) in paths.items():
        path = Path(os.environ.get(name) or fallback).resolve()
        tool = path / child
        if not tool.is_file() or not os.access(tool, os.X_OK):
            raise SystemExit(f'账号联调缺少 {name}，请按 scripts/review/README.md 指定本地工具位置。')
        locations[name] = str(path)
    return locations
