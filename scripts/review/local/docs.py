"""Verify the current reading path offline. Historical reports stay historical."""
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[3]
GUIDES = (
    'README.md', 'CONTRIBUTING.md', 'docs/STATUS.md', 'docs/STUDENT.md',
    'docs/operations/HANDOVER.md', 'docs/operations/RUNBOOK.md', 'docs/operations/OPERATOR.md',
    'docs/operations/CONTROL-02-RECOVERY.md', 'scripts/operations/workspace_components/README.md',
    'scripts/README.md', 'scripts/operations/README.md', 'scripts/operations/releases/README.md',
    'scripts/review/README.md',
    'web/lab-portal/README.md', 'services/lab-policy/README.md', 'services/lab-runtime/README.md',
    'services/resource-accounting/README.md', 'deploy/workspace-templates/README.md',
    'deploy/workspace-images/README.md', 'deploy/workspace-images/gpu-dev/README.md',
    'docs/design/GPU-CREDITS.md', 'contracts/README.md', 'contracts/training-hardware.md', 'services/lab-storage/README.md',
    'deploy/coder-candidate/r45/thesis/lab_papers/README.md',
    'scripts/operations/r76/README.md', 'scripts/operations/r77/README.md', 'scripts/operations/r79/README.md',
    'deploy/coder-candidate/r50/cloud/README.md', 'deploy/platform/nextcloud/README.md',
)
LINK = re.compile(r'\[[^\]\n]+\]\(([^()\s]+)\)')


def links(file):
    for n, line in enumerate(file.read_text().splitlines(), start=1):
        for raw in LINK.findall(line):
            url = urlsplit(raw)
            # With no Cloud session, the generic login page loses the paper destination.
            if url.hostname == 'cloud.lab.apple1ab.site' and url.path.rstrip('/') == '/apps/lab_papers':
                raise ValueError(
                    f'{file.relative_to(ROOT)}:{n} use the paper sign-in link with redirectUrl '
                    'so first-time visitors return to the paper app'
                )
            if url.scheme or url.netloc or not url.path:
                continue
            target = (file.parent / unquote(url.path)).resolve()
            if not target.is_relative_to(ROOT) or not target.exists():
                raise ValueError(f'{file.relative_to(ROOT)}:{n} missing repository path {url.path}')
            yield target


def check_release(status, report, pins):
    current = re.findall(r'\[本次验收\]\(([^()\s]+)\)', status.read_text())
    if len(current) != 1 or (status.parent / current[0]).resolve() != report:
        raise ValueError('README and STATUS must link to the same current acceptance report')
    for label in (f"后端组合 `{pins['backend']}`", f"门户 `{pins['portal']['release']}`"):
        if label not in status.read_text():
            raise ValueError(f'Update STATUS for {label}')


def main():
    # The top-level README selects the current report. Do not require old
    # deployment reports to track current binaries or moved historical files.
    handover = ROOT / 'docs/operations/HANDOVER.md'
    if ROOT / 'docs/STATUS.md' not in links(handover) or re.search(
        r'\[本次验收\]\([^)]*COORDINATOR-R\d+', handover.read_text()
    ):
        raise ValueError('Link the handover to current status for the latest release')
    reports = [path for path in links(ROOT / 'README.md') if path.parent == ROOT / 'docs/reports']
    if len(reports) != 1:
        raise ValueError('README must point to the current acceptance report')
    guides = [ROOT / name for name in GUIDES] + reports
    count = sum(1 for guide in guides for _ in links(guide))
    print(f'PASS {len(guides)} current guides and {count} local references')
    cmd = [sys.executable, '-IB', ROOT / 'scripts/operations/labctl.py', 'versions']
    pins = json.loads(subprocess.check_output([*cmd, '--json']))
    check_release(ROOT / 'docs/STATUS.md', reports[0], pins)
    table = subprocess.check_output([*cmd, '--markdown'], text=True).strip()
    sections = reports[0].read_text().split('\n## 发布记录\n')
    if len(sections) != 2 or not table or sections[1].strip() != table:
        raise ValueError(f"Refresh the final 发布记录 section of {reports[0].name} with labctl.py versions --markdown")
    print('PASS acceptance report matches local service, catalog, portal and template versions')


if __name__ == '__main__':
    main()
