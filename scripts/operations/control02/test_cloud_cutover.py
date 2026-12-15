import json
from pathlib import Path
import runpy
import secrets
import tempfile
import unittest
from unittest.mock import Mock,patch

u=runpy.run_path(str(Path(__file__).with_name('cloud_cutover.py')))


class Cutover(unittest.TestCase):
    def test_seed_isolated(self):
        spec=u['seed_spec']('test')['spec']
        volumes={v['name'] for v in spec['volumes']}
        self.assertEqual(volumes,{'html','db','app-tmp','db-tmp','socket'})
        self.assertFalse(spec['automountServiceAccountToken'])
        for role in spec['containers']:
            self.assertTrue(all(m['name'] in volumes for m in role['volumeMounts']))
        self.assertNotIn('nextcloud-data',json.dumps(spec))
        claim,pv,pvc=u['data']()
        self.assertEqual(pv['claimRef']['name'],claim)
        self.assertEqual(pvc['volumeName'],claim)
        self.assertEqual(pv['accessModes'],['ReadWriteOnce'])
        self.assertTrue(pv['local']['path'].endswith('/cloud-nas/live-data'))
        compile(u['remote'](),'remote','exec')

    def test_archive(self):
        d=u['daily']
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            test=folder/'source'
            test.write_bytes(secrets.token_bytes(400))
            key=secrets.token_bytes(32)
            meta=d['archive'](['tar','-czf','-','-C',tmp,'source'],folder,key,'files')
            self.assertGreater(meta[0],400)
            blob=next(folder.glob('*.aes'))
            blob.write_bytes(blob.read_bytes()[:-1])
            from cryptography.exceptions import InvalidTag
            with self.assertRaises(InvalidTag):
                d['cloud']['recover'](folder,key,'files',meta,None)

    def test_failure_boundaries(self):
        for point,expected in [('seed',False),('health',True),('switch',None)]:
            with self.subTest(point=point),tempfile.TemporaryDirectory() as tmp:
                base=Path(tmp)
                new=base/'new'
                f=u['freeze']
                mocks={x:Mock() for x in ('run','install','wait_jobs','quiet','inspect','seed','k',
                                          'scale','health','rollback','switch')}
                mocks['run'].return_value=b'false'
                mocks[point].side_effect=RuntimeError(point)
                daily={'b':{'atomic':Mock()},'snapshot':Mock(return_value=(b'x',{'counts':[]})),
                       'finish':Mock()}
                with patch.dict(f.__globals__,dict(mocks,daily=daily,
                        link={'CURRENT':base,'switch':mocks['switch']},
                        r={'web':{'unpack':Mock()},'service':lambda:'svc'})):
                    with self.assertRaisesRegex(RuntimeError,point):
                        f(base,new,base,new,'svc',None,'seed',base)
                if expected is None:
                    mocks['rollback'].assert_not_called()
                else:
                    mocks['rollback'].assert_called_once_with(base,expected)

    def test_uncertain_writer(self):
        f=u['rollback']
        run=Mock()
        with patch.dict(f.__globals__,scale=Mock(side_effect=RuntimeError('unknown')),run=run):
            with self.assertRaisesRegex(RuntimeError,'unknown'):
                f(Path('/tmp'),True)
            run.assert_not_called()

    def test_export_truncation(self):
        import hashlib
        dump=b'PGDMP'+secrets.token_bytes(80000)
        data=hashlib.sha256(dump).hexdigest().encode()+b'  /trial/file\n'+dump
        verify=u['daily']['verified_dump']
        self.assertEqual(verify(data),dump)
        for bad in (data[:-1],data+b'x',b''):
            with self.assertRaises(RuntimeError):
                verify(bad)

    def test_retry_scoped_to_inactive_generation(self):
        code=u['remote'](True)
        compile(code,'remote','exec')
        self.assertIn('    preserve(base)\n    prepare(base)',code)
        self.assertNotIn('preserve(base)',u['remote']())
        for replicas,generation in ((1,1),(0,2)):
            obj={'metadata':{'uid':u['retry']['uid'],'generation':generation},
                 'spec':{'replicas':replicas},'status':{'replicas':replicas}}
            with self.assertRaises(RuntimeError):
                u['retry']['standby'](lambda *args:json.dumps(obj))

    def test_incomplete_input_cannot_start_restore(self):
        from unittest.mock import MagicMock
        proc=MagicMock()
        proc.__enter__.return_value=proc
        proc.stdin.write.return_value=10
        proc.stdout.readline.return_value=b'7 bad\n'
        proc.wait.return_value=1
        f=u['transfer']
        with patch.object(u['subprocess'],'Popen',return_value=proc),patch.dict(
                u['t'],execute=Mock(return_value=b'')):
            with self.assertRaisesRegex(RuntimeError,'failed to confirm'):
                f('test',b'PGDMP12345')
        self.assertEqual(proc.wait.call_count,3)
