#!/usr/bin/env python3
"""Check root preflight read-only boundaries without using root or touching storage."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('r30_host',ROOT/'deploy/coder-candidate/storage-r30/host_step.py')
host=importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)


class Cases(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.bundle=Path(self.temp.name)
        (self.bundle/'private').mkdir()
        self.owner='11111111-1111-4111-8111-111111111111'
        self.home={'owner_id':self.owner,'backend_kind':'nfs','volume':'registered-home',
                   'project_id':100000,'hard_limit_bytes':107374182400}
        (self.bundle/'private/homes.json').write_text(json.dumps({'homes':[self.home]}))
        self.raw={'storage':{'filesystem_uuid':'fixture-uuid'},'stateDir':'/var/lib/fixture'}
        self.executor={'helper':'/usr/bin/true','device':'/dev/sda1'}
        self.mount={'filesystems':[{'target':'/data','source':'/dev/sda1','fstype':'ext4',
                     'uuid':'fixture-uuid','options':'rw,prjquota'}]}
        self.registry={'users':{self.owner:{'state':'READY','project_id':100000,
                       'binding':{'volume':'registered-home'}}}}

    def run_preflight(self,registry):
        calls=[]
        def read(argv,**kwargs):
            calls.append(argv[1:])
            if argv[1]=='state':
                data={'accounting':True,'enforcement':True}
            elif argv[1]=='get':
                data={'blocks':104857600,'bytesUsed':4096}
            else:
                raise AssertionError('preflight attempted a non-read quota command')
            return type('Result',(),{'returncode':0,'stdout':json.dumps(data)})()
        with patch.object(host.subprocess,'check_output',return_value=json.dumps(self.mount)), \
             patch.object(host.subprocess,'run',side_effect=read), \
             patch.object(host,'root_json',return_value=registry):
            host.kernel_preflight(self.bundle,self.raw,self.executor)
        return calls

    def test_registered_capacity_uses_only_state_and_get(self):
        self.assertEqual([x[0] for x in self.run_preflight(self.registry)],['state','get'])

    def test_wrong_registered_project_rejected(self):
        self.registry['users'][self.owner]['project_id']=200000
        with self.assertRaisesRegex(ValueError,'registry'):
            self.run_preflight(self.registry)

    def test_wrong_mount_rejected_before_kernel_call(self):
        self.mount['filesystems'][0]['target']='/'
        with self.assertRaisesRegex(ValueError,'data mount'):
            self.run_preflight(self.registry)


if __name__=='__main__':
    unittest.main(verbosity=2)
