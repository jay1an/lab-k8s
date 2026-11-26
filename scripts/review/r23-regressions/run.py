#!/usr/bin/env python3
"""Run narrow coordinator regressions without editing worker product trees."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
parser = argparse.ArgumentParser()
parser.add_argument('mode', choices=['policy', 'portal'])
parser.add_argument('--source', type=Path, required=True, help='Worker repository root')
args = parser.parse_args()
task = ROOT / 'target' / 'review-r23'
task.mkdir(parents=True, exist_ok=True)
env = dict(os.environ)
with tempfile.TemporaryDirectory(prefix=args.mode + '-', dir=task) as tmp:
    temp = Path(tmp)
    if args.mode == 'policy':
        source = args.source.resolve() / 'services/lab-policy'
        overlay = {'Replace': {
            str(source / 'internal/coderaccess/coordinator_r23_test.go'): str(HERE / 'coder_route_test.go'),
            str(source / 'internal/httpapi/coordinator_r23_test.go'): str(HERE / 'metadata_shape_test.go'),
        }}
        config = temp / 'overlay.json'
        config.write_text(json.dumps(overlay))
        env.update(GOTOOLCHAIN='local', GOPROXY='off')
        cmd = ['/home/jay1an/coder/tools/go/bin/go', 'test', '-overlay=' + str(config),
               './internal/coderaccess', './internal/httpapi', '-run', '^TestCoordinatorR23', '-count=1', '-timeout=30s']
        cwd = source
    else:
        source = args.source.resolve() / 'web/lab-portal'
        for name in ['src', 'public']:
            if (source / name).exists(): shutil.copytree(source / name, temp / name)
        for file in source.iterdir():
            if file.is_file(): shutil.copy2(file, temp / file.name)
        (temp / 'node_modules').symlink_to((source / 'node_modules').resolve(), target_is_directory=True)
        shutil.copy2(HERE / 'portal.test.tsx', temp / 'src/tests/coordinator-r23.test.tsx')
        node = '/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin'
        env['PATH'] = node + ':' + env['PATH']
        cmd = [node + '/node', str(temp / 'node_modules/vitest/vitest.mjs'), 'run',
               'src/tests/coordinator-r23.test.tsx', '--reporter=dot']
        cwd = temp
    result = subprocess.run(cmd, cwd=cwd, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (task / (args.mode + '-regressions.log')).write_text(result.stdout)
    plain = re.sub(r'\x1b\[[0-9;]*m', '', result.stdout)
    concise = [line for line in plain.splitlines() if re.match(
        r'^(--- FAIL|    coordinator|FAIL|ok\s| FAIL|AssertionError|TestingLibraryElementError|Error: expect| Test Files|      Tests|   Duration)', line)]
    print('\n'.join(concise) if concise else plain[-3000:])
    raise SystemExit(result.returncode)
