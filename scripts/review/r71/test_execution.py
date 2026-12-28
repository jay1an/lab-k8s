"""Exercise reviewer cancellation with real child processes but no test services."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local import execution


class ReviewProcessTests(unittest.TestCase):
    def test_exit_status_and_original_signals(self):
        signals = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)
        original = [signal.getsignal(s) for s in signals]
        with execution.cancellation():
            result = execution.run_step([sys.executable, '-IB', '-c', 'raise SystemExit(9)'],
                                        cwd=Path.cwd(), env=os.environ)
            self.assertEqual(result, 9)
        self.assertEqual(original, [signal.getsignal(s) for s in signals])

    def wait_for_marker(self, path, process=None):
        deadline = time.monotonic() + 8
        while not path.exists():
            if process is not None:
                self.assertIsNone(process.poll())
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.03)

    def test_launcher_exit_reaches_the_fixture(self):
        # Model --committed -> check.py -> fixture. Only signal this test's own launcher.
        driver = [sys.executable, '-IBu', Path(__file__).resolve(), 'checker', 'checker']
        for signum in (signal.SIGTERM, signal.SIGKILL):
            with self.subTest(signal=signum), tempfile.TemporaryDirectory() as work:
                folder = Path(work)
                with subprocess.Popen(driver, cwd=work, start_new_session=True) as parent:
                    try:
                        self.wait_for_marker(folder / 'ready', parent)
                        parent.send_signal(signum)
                        status = parent.wait(timeout=10)
                        if signum == signal.SIGTERM:
                            self.assertEqual(status, 128 + signum)
                            self.assertTrue((folder / 'cleaned').is_file())
                        else:
                            self.assertEqual(status, -signum)
                            self.wait_for_marker(folder / 'cleaned')
                        self.assertFalse((folder / 'in-use').exists())
                    finally:
                        if parent.poll() is None:
                            parent.kill()

    def test_lost_launcher_before_start_creates_no_child(self):
        with patch.object(subprocess, 'Popen') as start, self.assertRaises(execution.Cancelled):
            execution.run_step([], cwd=Path.cwd(), env=os.environ, parent_pid=-1)
        start.assert_not_called()

    def test_unresponsive_child_is_stopped_in_its_own_group(self):
        proc = Mock(pid=12345)
        proc.poll.return_value = None
        proc.wait.side_effect = [subprocess.TimeoutExpired('fixture', 1)] * 2 + [-9]
        with patch.object(os, 'killpg') as send:
            execution._stop(proc, 1)
        self.assertEqual([item.args for item in send.call_args_list],
                         [(proc.pid, sig) for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL)])


def fixture():
    signal.alarm(15)
    Path('in-use').touch()
    try:
        Path('ready').touch()
        signal.pause()
    except KeyboardInterrupt:
        pass
    finally:
        # A checker using subprocess.run would kill this process before it exits.
        time.sleep(0.35)
        Path('in-use').unlink()
        Path('cleaned').touch()


if __name__ == '__main__':
    if sys.argv[1:] == ['fixture']:
        fixture()
    elif sys.argv[1:2] == ['checker']:
        with execution.cancellation():
            try:
                command = [sys.executable, '-IBu', __file__, sys.argv[2]]
                parent = None
                if sys.argv[2] == 'checker':
                    command.extend(['fixture', str(os.getpid())])
                else:
                    parent = int(sys.argv[3])
                sys.exit(execution.run_step(command, cwd=Path.cwd(), env=os.environ, grace=4,
                                            parent_pid=parent))
            except execution.Cancelled as exc:
                sys.exit(exc.exit_code)
    else:
        unittest.main()
