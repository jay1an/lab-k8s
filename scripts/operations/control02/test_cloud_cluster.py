from pathlib import Path
import runpy
import unittest

t=runpy.run_path(str(Path(__file__).with_name('cloud_kube_trial.py')))
c=t['cluster']


class CloudCluster(unittest.TestCase):
    def test_paths(self):
        spec=c['probe']('test')['spec']
        self.assertFalse(spec['automountServiceAccountToken'])
        self.assertEqual(spec['nodeSelector'],{'kubernetes.io/hostname':'lab-control-02'})
        self.assertEqual(len(c['paths']),4)
        for key in c['paths']:
            claim,pv,pvc=c['volume'](key)
            self.assertEqual(pv['accessModes'],['ReadOnlyMany'])
            self.assertEqual(pv['claimRef'],{'namespace':'lab-cloud','name':claim})
            self.assertEqual(pvc['volumeName'],claim)
            self.assertTrue(Path(pv['local']['path']).is_relative_to(c['rt']['base']))
        for v in spec['volumes']:
            if 'persistentVolumeClaim' in v:
                self.assertTrue(v['persistentVolumeClaim']['readOnly'])

    def test_no_live_writes(self):
        for real in (True,False):
            spec=t['pod_spec']('probe',real)['spec']
            self.assertFalse(spec['automountServiceAccountToken'])
            self.assertEqual(len(spec['containers']),4)
            for vol in spec['volumes']:
                if 'emptyDir' in vol:
                    self.assertEqual(vol['emptyDir']['medium'],'Memory')
                else:
                    self.assertIn(vol['name'],['datasets','models'])
                    self.assertTrue(vol['persistentVolumeClaim']['readOnly'])
            for container in spec['containers']:
                self.assertTrue(container['securityContext']['readOnlyRootFilesystem'])
                self.assertNotIn('ports',container)
                self.assertNotIn('hostPort',str(container))

    def test_separate_state(self):
        for role in ('app','db'):
            name,pv,pvc=t['state_volume'](role)
            self.assertEqual(pv['accessModes'],['ReadWriteOnce'])
            self.assertEqual(pv['persistentVolumeReclaimPolicy'],'Retain')
            self.assertEqual(pvc['volumeName'],name)
            self.assertEqual(Path(pv['local']['path']),t['state']['base']/role)
            self.assertNotIn('nas',pv['local']['path'])
            self.assertEqual(pv['capacity'],pvc['resources']['requests'])
        with self.assertRaises(KeyError):
            t['state_volume']('datasets')
