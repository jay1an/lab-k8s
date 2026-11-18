"""Real CLI output and queue fields at the storage adapters; no root/live writes."""
import datetime
import json
from pathlib import Path
import tempfile
import types
import unittest

from fakes import USER
from lab_storage import kube, model, runner
import nfs_export


class CoordinatorTransport(unittest.TestCase):
    def test_kubectl_create_explicitly_requests_json(self):
        with tempfile.TemporaryDirectory() as d:
            cli=Path(d)/'kubectl'
            cli.write_text('''#!/usr/bin/python3
import sys,json
body=json.load(sys.stdin)
args=sys.argv[1:]
is_json=any(args[i] in ('-o','--output') and args[i+1]=='json' for i in range(len(args)-1)) or '--output=json' in args
print(json.dumps(body) if is_json else 'persistentvolume/fixture created')
''')
            cli.chmod(0o700)
            result=kube.Kubectl(str(cli),'/dev/null').create({'apiVersion':'v1','kind':'PersistentVolume','metadata':{'name':'fixture'}})
            self.assertEqual(result['metadata']['name'],'fixture')

    def test_real_exportfs_format_omits_positive_subtree_flag(self):
        path='/data/lab-storage-platform/users/'+USER.replace('-','')+'/home'
        table=path+'\n\t\t10.0.0.213/32(sync,wdelay,hide,sec=sys,rw,secure,root_squash,no_all_squash)\n'
        entry={'path':path,'clients':['10.0.0.213/32'],'readOnly':False}
        self.assertTrue(nfs_export.verify_table([entry],table)['ok'])
        self.assertFalse(nfs_export.verify_table([entry],table.replace('hide,','hide,no_subtree_check,'))['ok'])

    def test_resize_queue_fields_reach_executor(self):
        raw={'task_id':'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','coder_user_id':USER,
             'namespace':model.namespace_for(USER),'quota_bytes':64<<20,'username':'qa',
             'attempt':1,'lease_id':'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','worker_id':'review-worker',
             'leased_until':'2099-01-01T00:00:00Z','operation':'resize','previous_quota_bytes':32<<20}
        seen=[]
        class Captured(Exception):pass
        def provision(body):
            seen.append(body)
            raise Captured()
        r=object.__new__(runner.Runner)
        r.state=types.SimpleNamespace(load=lambda _:None)
        r.service=types.SimpleNamespace(kube=types.SimpleNamespace(namespace_owner=lambda _:USER),provision=provision)
        with self.assertRaises(Captured):r.handle(raw)
        self.assertEqual(seen[0].get('operation'),'resize')
        self.assertEqual(seen[0].get('previous_quota_bytes'),32<<20)
