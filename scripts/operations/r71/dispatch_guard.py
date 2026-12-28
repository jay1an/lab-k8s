"""Defer new training phases only while the Runtime binary is being replaced.

Policy takes the shared transaction key in training_dispatch.go. The publisher
must take its exclusive counterpart before its final idle check. A session lock
keeps no open database transaction, writes no flag and dies with the connection.
"""

from contextlib import contextmanager, nullcontext
import os
import select
import subprocess
import time

import policy_summary
from release_bundle import context
from r71.versions import GUARDED_APIS

KEY = "'training_jobs'::regclass::oid::int, hashtext('lab-policy/training-dispatch')"
ACQUIRE = (
    "SET default_transaction_read_only=on; SET statement_timeout='3s'; SET idle_session_timeout='5min'; "
    f"SELECT pg_try_advisory_lock({KEY});"
)
RELEASE = f"SELECT pg_advisory_unlock({KEY});"


def for_switch(before, after):
    if before.controller != after.controller and before.api != after.api:
        raise ValueError('change one backend service at a time')
    if before.controller == after.controller or before.api not in GUARDED_APIS:
        return nullcontext(lambda: None)
    return hold(['kubectl', '--context', context, *policy_summary.EXEC, '-i', *policy_summary.PSQL])


def _require_true(session, sql):
    try:
        session.stdin.write((sql + '\n').encode())
        session.stdin.flush()
        # A streamed acknowledgement can arrive in more than one packet.
        deadline = time.monotonic() + 10
        answer = b''
        while len(answer) < 2:
            readable, _, _ = select.select([session.stdout], [], [], max(0, deadline - time.monotonic()))
            if not readable or not (chunk := os.read(session.stdout.fileno(), 16)):
                break
            answer += chunk
        if answer == b't\n':
            return
    except OSError:
        pass
    raise RuntimeError('无法确认训练调度暂停状态，请核对服务版本和当前任务')


@contextmanager
def hold(command, *, env=None):
    # psql -X -f reads the pipe without prompts or automatic reconnect.
    # Ping this same session before patching, including an automatic rollback.
    with subprocess.Popen(
        [*command, '-f', '-'], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as session:
        try:
            _require_true(session, ACQUIRE)
            yield lambda: _require_true(session, 'SELECT true;')
            _require_true(session, RELEASE)
        finally:
            try:
                session.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                session.kill()
                session.communicate(timeout=5)
