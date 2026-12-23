import copy
import gzip
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'operations'))
from release_bundle import Release,sha


def sample():
    return dict(metadata={'labels':{'app':'lab-policy'}},spec={
        'securityContext':{'runAsNonRoot':True,'runAsUser':10000,'runAsGroup':10000},
        'containers':[dict(name='lab-policy',image='localhost/lab-policy@sha256:'+'a'*64,
            imagePullPolicy='Never',env=[dict(name='DATABASE',valueFrom={'secretKeyRef':{}})],
            securityContext={'allowPrivilegeEscalation':False,'readOnlyRootFilesystem':True},
            volumeMounts=[dict(name='catalog',mountPath='/catalog')])],
        'volumes':[dict(name='catalog',configMap={'name':'catalog'})]})


class Bundle(unittest.TestCase):
    data=b'\x7fELF\x02\x01'+bytes(12)+b'>\0test'

    def create(self,extra=b''):
        return Release('lab-policy','lab-policy',self.data+extra,sha(self.data+extra))

    def test_reject_invalid(self):
        with self.assertRaises(RuntimeError):
            Release('lab-policy','lab-policy',self.data,'a'*64)
        with self.assertRaises(RuntimeError):
            Release('lab-policy','lab-policy',b'X',sha(b'X'))
        wrong=sample()
        wrong['spec']['volumes'].append({'name':'other','hostPath':{}})
        with self.assertRaises(RuntimeError):
            self.create().template(wrong)

    def test_reconstruct_and_upgrade(self):
        original=sample()
        expected=copy.deepcopy(original)
        first=self.create()
        self.assertEqual(gzip.decompress(b''.join(first.parts)),self.data)
        changed=first.template(original)
        self.assertEqual(original,expected)
        second=self.create(b'changed')
        new=second.template(changed)
        init,=new['spec']['initContainers']
        app,=new['spec']['containers']
        self.assertEqual(app['env'],original['spec']['containers'][0]['env'])
        self.assertNotIn('env',init)
        self.assertNotIn('catalog',str(init))
        self.assertNotIn(first.key,str(new))
        self.assertIn(second.key,str(new))
        self.assertEqual([v['name'] for v in new['spec']['volumes']],['catalog','release-parts','release-bin'])
        self.assertTrue(app['volumeMounts'][1]['readOnly'])
        self.assertIn(second.digest,init['command'])


if __name__=='__main__':
    unittest.main()
