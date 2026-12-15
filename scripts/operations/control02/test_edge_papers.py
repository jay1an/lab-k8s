import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest

here=Path(__file__).resolve().parent
gateway=runpy.run_path(str(here/'edge_switch.py'))
release=runpy.run_path(str(here/'paper_release.py'))
receiver=runpy.run_path(str(here.parent/'nextcloud-paper-receiver.py'))


class Release(unittest.TestCase):
    def test_specific_hosts(self):
        raw='address=/lab.apple1ab.site/192.168.1.205\n'
        result=gateway['render'](raw)
        self.assertTrue(result.startswith(raw))
        self.assertEqual(result.count('192.168.1.206'),4)
        with self.assertRaises(RuntimeError):
            gateway['render'](result)

    def test_read_only_claim(self):
        base=release['r']['production']()['spec']['template']
        actual=release['updated'](base)['spec']
        self.assertEqual(actual['hostAliases'][0]['ip'],'192.168.1.206')
        self.assertTrue(actual['volumes'][-1]['persistentVolumeClaim']['readOnly'])
        users=[c['name'] for c in actual['containers'] if release['mount'] in c['volumeMounts']]
        self.assertEqual(users,['app'])
        self.assertTrue(release['mount']['readOnly'])
        self.assertEqual(base['spec']['hostAliases'][0]['ip'],'192.168.1.205')


class Receiver(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.sid=sid='ab'*12
        self.source=Path(tmp.name)/'app'
        self.store=Path(tmp.name)/'private'
        self.record=self.source/'papers'/(sid+'.json')
        self.event=self.store/'events'/(sid+'.json')
        self.proof=self.store/'receipts'/(sid+'.json')
        self.final=self.store/'by-year/1999'/('paper-'+sid)
        self.batch=self.source/'archive-receive'/sid
        self.record.parent.mkdir(parents=True)
        content=b'test article'
        name='论文信息.txt'
        data=dict(owner_id='student',archived_by='teacher',title='=title\n年份：2026',publication='',
                  year=1999,body='',doi='',state='QUEUED_FOR_WATCHER')
        sha=hashlib.sha256(content).hexdigest()
        self.record.write_text(json.dumps(dict(data,id=sid,batch_dir=sid,attachment=name,bytes=len(content),sha256=sha)))
        for p in [self.batch,self.source/'files'/sid]:
            p.mkdir(parents=True)
            (p/name).write_bytes(content)
        (self.batch/'MANIFEST.json').write_text(json.dumps(dict(data,submission_id=sid,
            immutable_submission=False,files=[dict(name=name,sha256=sha)])))

    def cycle(self):
        receiver['cycle'](self.source,self.store,True)

    def test_repair_and_mismatch(self):
        self.cycle()
        old=self.proof.read_bytes()
        self.assertEqual(json.loads(old)['year'],1999)
        self.assertEqual((self.final/'attachment').read_bytes(),b'test article')
        self.assertEqual((self.final/'论文信息.txt').read_text().splitlines()[-1],'年份：1999')
        self.proof.unlink()
        self.cycle()
        self.assertEqual(self.proof.read_bytes(),old)
        self.final.chmod(0o700)
        p=self.final/'attachment'
        p.chmod(0o600)
        p.write_bytes(b'fake article')
        with self.assertRaises(ValueError):
            self.cycle()
        self.assertFalse(self.proof.exists())
        self.assertTrue(self.event.exists())

    def test_unconfirmed(self):
        doc=json.loads(self.record.read_bytes())
        doc['state']='PENDING'
        self.record.write_text(json.dumps(doc))
        self.cycle()
        self.assertFalse(self.final.exists())

    def test_reject_link(self):
        p=self.batch/'论文信息.txt'
        p.unlink()
        p.symlink_to(self.source/'files'/self.sid/p.name)
        with self.assertRaises(ValueError):
            self.cycle()
        self.assertFalse(self.proof.exists())
