from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

here = Path(__file__).resolve().parent
t = runpy.run_path(str(here/'cloud_runtime_target.py'))
op = runpy.run_path(str(here/'cloud_prepare_runtime.py'))


class Runtime(unittest.TestCase):
    def test_offline_probe(self):
        spec = op['probe']()['spec']
        self.assertFalse(spec['automountServiceAccountToken'])
        self.assertEqual(spec['nodeSelector']['kubernetes.io/hostname'],'lab-control-02')
        self.assertNotIn('volumes',spec)
        self.assertEqual(len(spec['containers']),4)
        for c in spec['containers']:
            self.assertEqual(c['imagePullPolicy'],'Never')
            self.assertTrue(c['securityContext']['readOnlyRootFilesystem'])
            self.assertIn(c['command'][-1],['-v','-V','--version'])

    def test_mount_policy(self):
        for name in t['names']:
            body = t['unit'](name)
            self.assertIn('Options=ro,nosuid,nodev,noexec,',body)
            self.assertIn('What=192.168.1.201:/nas/'+name+'\n',body)
            self.assertIn(',hard,',body)
        for name in ('','..','/nas','other'):
            with self.assertRaises(RuntimeError):
                t['unit'](name)

    def test_cache(self):
        source = {ref:r for ref,(r,d,n) in t['images'].items()}
        dest = {t['alias'](n,d):d for r,d,n in t['images'].values()}
        with patch.dict(t['stage'].__globals__,cache=lambda ns: dest if ns=='k8s.io' else source):
            t['stage']()
            dest[next(iter(dest))]='invalid'
            with self.assertRaisesRegex(RuntimeError,'drift'):
                t['stage']()

    def test_rollback_only_new(self):
        with tempfile.TemporaryDirectory() as tmp:
            units = Path(tmp)
            base = units/'mounts'
            base.mkdir(mode=0o700)
            previous = units/'datasets.mount'
            calls = []
            def fake(*args):
                if args[0]=='systemd-escape':
                    return Path(args[-1]).name+'.mount'
                if args[0]=='findmnt':
                    return '192.168.1.201:/nas/datasets nfs4 ro,hard,nosuid,nodev,noexec'
                return ''
            def invoke(args, **kwargs):
                calls.append(args)
                if args[:2]==['systemctl','start']:
                    raise subprocess.CalledProcessError(1,args)
            actual = Path.stat
            def stat(p,*a,**kw):
                result = actual(p,*a,**kw)
                if p==base or p==base/'datasets':
                    return type('S',(),dict(st_uid=0 if p==base else 99, st_mode=result.st_mode))
                return result
            with patch.dict(t['mounts'].__globals__,base=base,out=fake), \
                    patch.object(Path,'is_mount',lambda p:p==base/'datasets'), \
                    patch('subprocess.run',side_effect=invoke):
                (base/'datasets').mkdir()
                previous.write_text(t['mounts'].__globals__['unit']('datasets'))
                def fake_stat(p,*a,**kw):
                    r=stat(p,*a,**kw)
                    return type('S',(),dict(st_uid=0,st_mode=r.st_mode)) if p==previous else r
                with patch.object(Path,'stat',fake_stat), self.assertRaises(subprocess.CalledProcessError):
                    t['mounts'](units)
                self.assertEqual(list(units.glob('*.mount')),[previous])
                self.assertNotIn(['systemctl','stop','datasets.mount'],calls)
                self.assertIn(['systemctl','stop','models.mount'],calls)
