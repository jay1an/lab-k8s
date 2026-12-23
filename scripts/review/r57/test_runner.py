"""No cluster calls, no credentials, no PostgreSQL. Exercise simultaneous operators."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

here=Path(__file__).resolve().parents[2]/'operations/r57'
sys.path.insert(0,str(here))
import runner_lock


class Runner(unittest.TestCase):
    def test_lock_is_exclusive_and_released_on_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)
            with self.assertRaisesRegex(RuntimeError,'timeout'),runner_lock.single_runner(path,'prepare'):
                with contextlib.redirect_stderr(io.StringIO()) as output,self.assertRaises(SystemExit) as ex:
                    with runner_lock.single_runner(path,'probe'):
                        self.fail('a duplicate probe started')
                self.assertEqual(ex.exception.code,75)
                self.assertIn('双节点准备',output.getvalue())
                self.assertEqual((path/'runner.lock').read_text(),'prepare')
                raise RuntimeError('timeout')
            self.assertEqual((path/'runner.lock').read_text(),'')
            with runner_lock.single_runner(path,'review'):
                self.assertEqual((path/'runner.lock').read_text(),'review')

    def test_previous_process_without_label(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)
            with (path/'runner.lock').open('a') as handler:
                runner_lock.fcntl.flock(handler, runner_lock.fcntl.LOCK_EX)
                with contextlib.redirect_stderr(io.StringIO()) as output,self.assertRaises(SystemExit):
                    with runner_lock.single_runner(path,'probe'):
                        self.fail('a duplicate probe started')
                self.assertIn('无需重试',output.getvalue())


if __name__=='__main__':
    unittest.main()
