"""Check with local Compose config only, no Docker engine or live stack."""
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch, Mock

bind = runpy.run_path(str(Path(__file__).resolve().parents[2]/'operations/nextcloud-library-bind.py'))
g = bind['main'].__globals__
sample = """services:
  app:
    image: test:local
    extra_hosts: ["idp.lab.apple1ab.site=192.168.1.205"]
    volumes:
      - html:/var/www/html
      - /example/archive:/archive-ro:ro
      - /example/store:/archive-store
  web:
    image: test:web
volumes:
  html:
"""


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name)/'compose.yaml'
        self.file.write_text(sample)
        self.file.chmod(0o600)
        scope = patch.dict(g, compose=self.file)
        scope.start()
        self.addCleanup(scope.stop)

    def test_delta(self):
        before = g['resolved'](self.file)
        self.file.write_text(g['render'](sample))
        after = g['resolved'](self.file)
        g['verify_delta'](before, after)
        after['services']['web']['image'] = 'other'
        with self.assertRaises(RuntimeError):
            g['verify_delta'](before, after)

    def exercise(self, apply, fail=False):
        prior = {'/var/www/html': ('volume','/example/vol',True),
                 '/archive-ro': ('bind','/example/archive',False),
                 '/archive-store': ('bind','/example/store',True)}
        real_run = g['run']

        def run(*args):
            if args[:2] == ('docker','compose'):
                return real_run(*args)
            return 'image' if args[1]=='image' else '/example/vol'

        restart = Mock(side_effect=[RuntimeError('test failure'), None] if fail else None)
        with patch.dict(g, run=run, identity=lambda:'image', mounts=lambda:prior,
                        source=lambda n:'/mnt/nas/'+n, baseline=lambda:None,
                        access={'verify_access':lambda:None}, link={'probe':lambda mode:[0,200,'ip',True]},
                        restart=restart, check_dirs=lambda:None), patch.object(g['os'],'chown'), \
                patch.object(g['os'],'geteuid',return_value=0):
            original = Path.stat
            def stat(p,*a,**kw):
                result = original(p,*a,**kw)
                if p == self.file:
                    return Mock(st_mode=result.st_mode,st_uid=0,st_gid=0)
                return result
            with patch.object(Path,'stat',stat):
                if fail:
                    with self.assertRaisesRegex(RuntimeError,'test failure'):
                        g['main'](apply)
                else:
                    g['main'](apply)
        self.assertEqual(restart.call_count, 2 if fail else int(apply))
        self.assertEqual(self.file.read_text(),g['render'](sample) if apply and not fail else sample)

    def test_preview(self):
        self.exercise(False)

    def test_apply(self):
        self.exercise(True)

    def test_rollback(self):
        self.exercise(True,True)


if __name__ == '__main__':
    unittest.main()
