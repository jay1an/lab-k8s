"""Cancellation for the Linux review CLI and its disposable test services."""
from contextlib import contextmanager
import os
import signal
import subprocess


class Cancelled(KeyboardInterrupt):
    """Allow fixtures and the committed-tree receipt to unwind before exiting."""

    @property
    def exit_code(self):
        return 128 + self.args[0]


def _cancel(number, _frame):
    raise Cancelled(number)


@contextmanager
def cancellation():
    signals = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    previous = {number: signal.signal(number, _cancel) for number in signals}
    try:
        yield
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


def _stop(process, grace):
    # Only address the new session created below. SIGINT lets the Python fixtures
    # stop their own services (some run in separate groups) and remove their data.
    for signum, timeout in ((signal.SIGINT, grace), (signal.SIGTERM, 5), (signal.SIGKILL, None)):
        if process.poll() is not None:
            return
        try:
            os.killpg(process.pid, signum)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=timeout)
            return
        except subprocess.TimeoutExpired:
            continue


def check_parent(parent_pid):
    # A committed-tree checker runs in a different session. The launcher can
    # be killed without getting a chance to notify it. Only compare PIDs:
    # never send a signal to an observed or supplied parent.
    if parent_pid is not None and os.getppid() != parent_pid:
        raise Cancelled(signal.SIGTERM)


def run_step(command, *, cwd, env, stdout=None, stderr=None, grace=45, parent_pid=None):
    # subprocess.run kills its direct child on KeyboardInterrupt. That can leave
    # the child's database, login service or temporary Cloud tree behind.
    check_parent(parent_pid)
    with subprocess.Popen(command, cwd=cwd, env=env, stdout=stdout, stderr=stderr,
                          start_new_session=True) as process:
        try:
            if parent_pid is None:
                return process.wait()
            while True:
                check_parent(parent_pid)
                try:
                    result = process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    continue
                check_parent(parent_pid)
                return result
        except KeyboardInterrupt:
            _stop(process, grace)
            raise
