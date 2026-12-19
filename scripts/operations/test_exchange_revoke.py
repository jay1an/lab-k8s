import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from exchange_revoke import revoke, Conflict


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan = dict(binding=dict(storage_id='s',nc_uid='alice'),storage_id='s',
                         generation=2, enabled=False,mode='revoked',nextcloud=dict(host='h',root='/s'))
        self.save()
        (self.root/'auth.json').write_text(json.dumps(
            dict(storage_id='s',nc_uid='alice',generation=2,enabled=False)))
        self.mount = dict(mount_id=7,mount_point='/我的实验文件',configuration=dict(host='h',root='/s'),
                          applicable_users=['alice'],storage='DAV')
        self.deleted = []
        self.mounts = [self.mount]
        self.events = []
        self.confirmed = True

    def save(self):
        (self.root/'plan.json').write_text(json.dumps(self.plan))

    def occ(self, args):
        if args[0]=='files_external:list':
            return SimpleNamespace(stdout=json.dumps(self.mounts))
        self.deleted.append(args)
        self.mounts=[]

    def run_job(self):
        return revoke(self.root,1,7,None,self.occ,lambda auth:self.events.append('publish'),
                      lambda:self.confirmed, sleep=self.events.append)

    def test_generation(self):
        self.plan['generation']=3
        self.save()
        with self.assertRaises(Conflict):
            self.run_job()
        self.assertEqual(self.events,[])

    def test_unconfirmed(self):
        self.confirmed=False
        with self.assertRaisesRegex(RuntimeError,'incomplete'):
            self.run_job()
        self.assertEqual(self.deleted,[])
        self.assertEqual(self.events,['publish',.25,'publish',1,'publish',3,'publish'])
        self.confirmed=True
        self.assertEqual(self.run_job()['phase'],'complete')
        self.assertEqual(self.deleted,[['files_external:delete','7','--yes']])

    def test_replacement(self):
        for change in [dict(mount_id=8),dict(applicable_users=['bob']),dict(applicable_groups=['all']),
                       dict(configuration=dict(host='other',root='/s'))]:
            self.mounts=[dict(self.mount,**change)]
            with self.assertRaises(Conflict):
                self.run_job()
        self.assertEqual(self.deleted,[])


if __name__=='__main__':
    unittest.main()
