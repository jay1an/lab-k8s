#!/usr/bin/env python3
"""Verify R7 TERM, TTL and Keycloak exit with exact launcher/run ownership."""
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'services/lab-policy/scripts/candidate/run_candidate.py'


def identity(pid):
    try:
        fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        return {'ppid': int(fields[1]), 'start_ticks': fields[19]}
    except (FileNotFoundError, ProcessLookupError):
        return None


def save(path, value):
    temp = path.with_suffix('.new')
    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as stream:
        json.dump(value, stream, indent=2)
    temp.replace(path)


def child(owner, public, ttl):
    sys.path.insert(0, str(SOURCE.parent))
    import run_candidate as worker
    checkpoint = worker.checkpoint

    def capture(stage):
        checkpoint(stage)
        children = []
        for proc in worker.PROCS:
            binary = str(proc.args[0])
            role = ('keycloak' if binary.endswith('/kc/bin/kc.sh') else
                    'coder' if binary == worker.CODER_BIN else 'policy')
            children.append({'pid': proc.pid, 'role': role, 'identity': identity(proc.pid)})
        save(owner, {'pid': os.getpid(), 'stage': stage, 'run': str(worker.RUN_DIR),
                     'children': children, 'databases': list(worker.DBS)})

    worker.checkpoint = capture
    sys.argv = [str(SOURCE), '--public-origin', public, '--ttl-seconds', str(ttl)]
    return worker.main()


def main():
    if len(sys.argv) > 1 and sys.argv[1] == '--child':
        return child(Path(sys.argv[2]), sys.argv[3], float(sys.argv[4]))
    sys.path.insert(0, str(SOURCE.parent.parent / 'experiment'))
    import auth5_oidc as helper
    out = ROOT / 'target/review-round7' / ('lifecycle-' + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, mode=0o700)
    rows = []
    for mode in ('startup-term', 'short-ttl', 'keycloak-exit'):
        owner = out / (mode + '-owner.json')
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            public = f'http://127.0.0.1:{probe.getsockname()[1]}'
        ttl = 4 if mode == 'short-ttl' else 120
        log = open(out / (mode + '.log'), 'w')
        os.chmod(log.name, 0o600)
        proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--child', str(owner), public, str(ttl)], stdout=log, stderr=subprocess.STDOUT)
        state, armed, fallback, leftovers = {}, False, False, []
        ready_at = None
        try:
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline and proc.poll() is None:
                if owner.exists():
                    state = json.loads(owner.read_text())
                    assert state['pid'] == proc.pid
                    handoff = Path(state['run']) / 'handoff.json'
                    if mode == 'startup-term' and state['stage'] in ('coder_ready', 'policy_starting') and not handoff.exists():
                        coder = next((c for c in state['children'] if c['role'] == 'coder'), None)
                        current = identity(coder['pid']) if coder else None
                        if current and current['ppid'] == proc.pid and current['start_ticks'] == coder['identity']['start_ticks']:
                            armed = True
                            proc.send_signal(signal.SIGTERM)
                            break
                    if mode != 'startup-term' and handoff.is_file():
                        ready_at = time.monotonic()
                        if mode == 'keycloak-exit':
                            kc = next(c for c in state['children'] if c['role'] == 'keycloak')
                            current = identity(kc['pid'])
                            if current and current['ppid'] == proc.pid and current['start_ticks'] == kc['identity']['start_ticks']:
                                os.kill(kc['pid'], signal.SIGKILL)
                                armed = True
                        else:
                            armed = True
                        break
                time.sleep(0.05)
            code = proc.wait(timeout=90 if armed else 5)
        except subprocess.TimeoutExpired:
            fallback = True
            proc.terminate()
            try:
                code = proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                code = proc.wait(timeout=5)
        finally:
            log.close()
        if owner.exists():
            state = json.loads(owner.read_text())
        live = []
        for kid in state.get('children', []):
            current = identity(kid['pid'])
            if current and current['start_ticks'] == kid['identity']['start_ticks']:
                live.append(kid['role'])
                fallback = True
                os.kill(kid['pid'], signal.SIGTERM)
        for name in state.get('databases', []):
            present = helper.psql(helper.DSN_BASE + '/postgres?sslmode=disable', "SELECT EXISTS(SELECT 1 FROM pg_database WHERE datname='" + name + "')") == 't'
            if present:
                leftovers.append(name)
                fallback = True
                helper.psql(helper.DSN_BASE + '/postgres?sslmode=disable', 'DROP DATABASE ' + name + ' WITH (FORCE)')
        handoff_gone = bool(state) and not (Path(state['run']) / 'handoff.json').exists()
        elapsed_ready = time.monotonic() - ready_at if ready_at else None
        passed = armed and code == (0 if mode == 'short-ttl' else 1) and handoff_gone and not fallback
        if mode == 'short-ttl':
            passed = passed and elapsed_ready >= 3
        rows.append({'case': mode, 'passed': bool(passed), 'launcher_exit': code, 'owned_handshake': armed,
                     'live_children_before_fallback': live, 'remaining_owned_databases': len(leftovers),
                     'handoff_retired': handoff_gone, 'fallback_cleanup': fallback, 'seconds_after_ready': elapsed_ready})
        save(out / 'review.json', {'observations': rows})
    print(json.dumps({'out': str(out), 'observations': rows}))
    return 0 if all(r['passed'] for r in rows) else 1


if __name__ == '__main__':
    sys.exit(main())
