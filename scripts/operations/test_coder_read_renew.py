"""No production access. Simulate the clock and the rotation subprocess."""
import datetime as dt
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

spec = importlib.util.spec_from_file_location('renew', Path(__file__).with_name('coder_read_renew.py'))
renew = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renew)


class TestRenew(unittest.TestCase):
    def test_threshold(self):
        now = dt.datetime.now(dt.timezone.utc)
        for seconds, expected in [(172801, False), (172800, True), (1, True), (-1, True)]:
            self.assertEqual(renew.due(now + dt.timedelta(seconds=seconds), now), expected)

    def test_run(self):
        now = dt.datetime.now(dt.timezone.utc)
        for hours, apply, count in [(120, True, 0), (47, False, 0), (47, True, 1), (-1, True, 1)]:
            with tempfile.TemporaryDirectory() as tmp:
                fake = Mock(return_value=b'kubernetes-admin@lab-gpu-cloud')
                calls = Mock()
                verify = Mock()
                keys = [(now+dt.timedelta(hours=hours), 'old'), (now+dt.timedelta(days=7), 'new')]
                with patch.multiple(renew, STATE=Path(tmp), kube=fake, metadata=Mock(side_effect=keys),
                                    log=Mock(), verify=verify, subprocess=calls), \
                        patch.object(renew.socket, 'gethostname', return_value='lab-control-01'):
                    renew.run(apply)
                    self.assertEqual(calls.run.call_count, count)
                    if apply:
                        verify.assert_called_once_with('new' if count else 'old')
                    self.assertFalse((Path(tmp)/'pending').exists())


if __name__ == '__main__':
    unittest.main()
