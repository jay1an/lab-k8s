import contextlib
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

t = runpy.run_path(str(Path(__file__).with_name('cloud_trial_target.py')))


class IsolatedWeb(unittest.TestCase):
    def test_web(self):
        f = t['web_trial']
        for error in (False, True):
            active = []
            @contextlib.contextmanager
            def service(tmp, uid, image, name, port, mounts, args):
                self.assertNotIn('--net-host', mounts)
                self.assertNotIn('--cni', mounts)
                active.append(port)
                try:
                    yield
                finally:
                    self.assertEqual(active.pop(), port)

            def request(path, status):
                self.assertEqual(active, [6379,8081,8080])
                if path == '/status.php':
                    return b'{"versionstring":"34.0.6","installed":true,"maintenance":false,"needsDbUpgrade":false}'
                if path == '/login?direct=1':
                    return b'<html>Nextcloud</html>'
                self.assertEqual(status,401)
                if error:
                    raise RuntimeError('denial check failed')
                return b''

            counters = iter((0,3))
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root/'config').mkdir()
                with patch.dict(f.__globals__, service=service, request=request, run=lambda args:None,
                                redis_calls=lambda:next(counters)), patch('os.unshare'), \
                        patch('socket.if_nameindex',return_value=[(1,'lo')]), \
                        patch('builtins.print'), patch('os.stat', wraps=t['os'].stat) as stat:
                    original = stat._mock_wraps
                    ns = iter([1,2])
                    def getstat(path,*args,**kwargs):
                        if path == '/proc/self/ns/net':
                            return type('NS',(),{'st_ino':next(ns)})
                        return original(path,*args,**kwargs)
                    stat.side_effect = getstat
                    if error:
                        with self.assertRaisesRegex(RuntimeError,'denial'):
                            f(root,'trial',[],root)
                    else:
                        f(root,'trial',[],root)
                    self.assertEqual(active,[])

    def test_no_redirect_following(self):
        with patch('http.client.HTTPConnection') as conn, patch('builtins.print'):
            conn.return_value.getresponse.return_value.status = 302
            with self.assertRaises(RuntimeError):
                t['request']('/login?direct=1',200)
            conn.return_value.request.assert_called_once()
            conn.return_value.close.assert_called_once()

    def test_network_isolation_required(self):
        with patch('os.unshare'), self.assertRaisesRegex(RuntimeError,'isolation'):
            t['web_trial'](None,None,None,None)
