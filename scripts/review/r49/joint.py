"""Run from the combined candidate root. Only disposable local data."""
import runpy
import sys
import tempfile
import unittest
from pathlib import Path

root = Path.cwd()
candidate = root/'deploy/coder-candidate/r49'
platform = root/'deploy/platform'
sys.path[:0] = list(map(str, (platform, candidate, candidate/'access')))
from exchange import contract, verify, backup
from identity.registry import Registry, BindingEvidence, RegistryError
from access.contract import Binding, BindingRegistry, AccessDenied
from access.store import ExchangeService, ExchangeStore
from access.workspace import workspace_plan, ExplicitTransfer

evidence = runpy.run_path(str(platform/'exchange/tests/test_exchange.py'))['evidence']
issuer = 'https://idp.example.invalid/realms/lab'
actor = 'synthetic-issuer'


def record(i, uid):
    return BindingEvidence(issuer, str(i), f'00000000-0000-4000-8000-{i:012}',
        f'nc-{i}', uid, storage_id=str(i)*32, attester=actor, workspaces=(f'ws-{i}',))


class Joint(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.db = Registry(str(self.base/'db'), [actor])
        self.addCleanup(self.db.close)
        for i in (1, 2):
            self.db.register(record(i, 31010+i))
        self.rows = self.db.export_bindings()
        self.plan = contract.candidate(self.rows, '192.168.1.201',
            clients=['lab-t4-01', 'lab-t4-02'], enable=True)
        a,b = [Binding(**r) for r in self.rows]
        self.a = a
        self.reg = BindingRegistry([a,b])
        self.store = ExchangeStore(self.base/'data')
        svc = ExchangeService(self.reg, self.store)
        self.ws = svc.workspace_session(a.coder_uuid)
        self.nc = svc.nextcloud_session(a.nc_uid)
        self.other = svc.workspace_session(b.coder_uuid)

    def test_handoff(self):
        obj = self.plan['objects'][0]
        w = workspace_plan(self.a, owner_coder_uuid=self.a.coder_uuid,
                           claim=obj['pvc']['metadata']['name'], enabled=True)
        self.assertEqual(w['generation'], self.a.generation)
        self.ws.write('样本.csv', b'abc')
        self.assertEqual(self.nc.read('样本.csv'), b'abc')
        self.assertFalse(self.other.list())
        self.nc.write('out', b'xyz')
        self.assertEqual(self.ws.read('out'), b'xyz')
        stop = self.db.revoke(self.a.storage_id,actor)
        self.reg.replace(Binding(**stop.contract_dict()))
        for session in (self.ws,self.nc):
            with self.assertRaises(AccessDenied):
                session.list()

    def test_namespace(self):
        for obj in self.plan['objects']:
            expected='coder-u-'+obj['binding']['coder_uuid']
            self.assertEqual(obj['pvc']['metadata']['namespace'],expected)
            self.assertEqual(obj['pv']['spec']['claimRef']['namespace'],expected)

    def test_stop_during_upload(self):
        def chunks():
            yield b'a'
            self.reg.disable(self.a.storage_id)
            yield b'b'
        with self.assertRaises(AccessDenied):
            self.ws.write('paused',b'ab',chunks=chunks())
        self.assertFalse((self.store.storage_root(self.a.storage_id)/'paused').exists())

    def test_unverified(self):
        data = evidence(self.plan)
        data['network']['status']='unverified'
        self.assertFalse(verify.verify(self.plan,data)['publishable'])

    def test_claim(self):
        data = evidence(self.plan)
        self.plan['objects'][0]['pvc']['spec']['volumeName']='unrelated'
        self.assertFalse(verify.verify(self.plan,data)['publishable'])

    def test_manifest_name(self):
        self.ws.write('backup-manifest.json',b'abc')
        v=backup.Vault(self.base/'vault')
        v.backup(self.rows[0],self.store.storage_root(self.a.storage_id),'daily')
        v.restore(self.rows[0],'daily',self.base/'restore')
        self.assertEqual((self.base/'restore/backup-manifest.json').read_bytes(),b'abc')

    def test_account_disabled(self):
        self.db.set_active(issuer,'1',False,actor)
        state = self.db.set_membership(issuer,'1',True,actor)
        self.assertFalse(state.enabled)

    def test_uid(self):
        with self.assertRaises(RegistryError):
            self.db.register(record(3,99))

    def test_partial(self):
        try:
            self.ws.write('data',b'abc',chunks=[b'a'])
        except (ValueError, OSError):
            self.assertFalse(self.nc.list())
        else:
            self.assertEqual(self.nc.read('data'),b'abc')

    def test_select(self):
        self.ws.write('data',b'abc')
        transfer=ExplicitTransfer(self.ws,self.base/'local')
        try:
            result=transfer.export(self.base/'local')
        except (ValueError,PermissionError,TypeError):
            return
        self.assertFalse(result)


if __name__=='__main__':
    unittest.main(verbosity=2)
