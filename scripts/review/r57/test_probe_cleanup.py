"""Exercise cleanup without calling sudo or containerd."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'operations/r57'))
import probe_cleanup as c


class Cleanup(unittest.TestCase):
    def setUp(self):
        self.ns=c.OLD
        self.pin='sha256:'+'a'*64
        self.ref='lab.local/personal@'+self.pin
        self.commands=[]
        self.rows={
            'namespaces list -q': self.ns,
            'containers list': 'CONTAINER IMAGE RUNTIME\nr57-probe-test '+self.ref+' runtime',
            'tasks list -q': 'r57-probe-test',
            'containers list -q':'r57-probe-test',
            'images list': 'REF TYPE DIGEST\n'+self.ref+' manifest '+self.pin,
            'content list -q':'',
            'snapshots list':'KEY PARENT KIND',
        }

    def fake(self,argv,**kw):
        self.assertEqual(argv[:3],c.SUDO)
        args=argv[3:]
        if args[0]=='--namespace':
            self.assertEqual(args[1],self.ns)
            args=args[2:]
        cmd=' '.join(args)
        if cmd not in self.rows:
            self.commands.append(cmd)
        return c.sp.CompletedProcess(argv,0,self.rows.get(cmd,''))

    def run_clean(self):
        with patch.object(c.sp,'run',self.fake):
            c.clean(self.ns,'test',self.pin)

    def test_order(self):
        self.run_clean()
        self.assertEqual(self.commands,['tasks delete --force r57-probe-test',
            'containers delete r57-probe-test','images rm --sync '+self.ref,'namespaces rm '+self.ns])

    def test_missing_namespace(self):
        self.rows['namespaces list -q']='k8s.io'
        self.run_clean()
        self.assertFalse(self.commands)

    def test_other_workload_or_digest(self):
        for field in ['containers list','tasks list -q','images list']:
            with self.subTest(field=field),patch.dict(self.rows,{field:self.rows[field]+'\nforeign'}):
                with self.assertRaises(RuntimeError):
                    self.run_clean()
                self.assertFalse(self.commands)

    def test_forbidden_namespace(self):
        self.ns='k8s.io'
        self.rows['namespaces list -q']=self.ns
        with self.assertRaises(ValueError):
            self.run_clean()
        self.assertFalse(self.commands)


if __name__=='__main__':
    unittest.main()
