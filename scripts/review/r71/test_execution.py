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

    def test_termination_reaches_the_fixture_and_waits_for_cleanup(self):
        # Model the process boundary between --committed, check.py and a fixture.
        # Signal the top-level process only, never the session running this test.
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            driver = [sys.executable, '-IBu', Path(__file__).resolve(), 'checker', 'checker', 'fixture']
            with subprocess.Popen(driver, cwd=work, start_new_session=True) as child:
                try:
                    deadline = time.monotonic() + 8
                    while not (folder / 'ready').exists():
                        self.assertIsNone(child.poll())
                        self.assertLess(time.monotonic(), deadline)
                        time.sleep(0.03)
                    child.terminate()
                    self.assertEqual(child.wait(timeout=10), 128 + signal.SIGTERM)
                    self.assertTrue((folder / 'cleaned').is_file())
                    self.assertFalse((folder / 'in-use').exists())
                finally:
                    if child.poll() is None:
                        child.kill()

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
                sys.exit(execution.run_step([sys.executable, '-IBu', __file__, *sys.argv[2:]],
                                            cwd=Path.cwd(), env=os.environ, grace=4))
            except execution.Cancelled as exc:
                sys.exit(exc.exit_code)
    else:
        unittest.main()
