#!/usr/bin/env python3
"""Exercise the R31 operator's scope and rollout guards without cluster writes."""
import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
OP=ROOT/'deploy/coder-candidate/home-pilot-r22/operator'
sys.path.insert(0,str(OP))
spec=importlib.util.spec_from_file_location('release_r31',OP/'control_release_r31.py')
release=importlib.util.module_from_spec(spec);spec.loader.exec_module(release)
PUBLIC={owner:['models','datasets'] for owner in release.PUBLIC_OWNERS}


class Cases(unittest.TestCase):
    def fixture(self,path,count=3):
        rows=[{'name':name,'image':'localhost/'+name+'@synthetic'} for name in ['lab-policy','lab-runtime','lab-portal']]
        targets=[]
        for ns,name,container in release.TARGETS:
            target={'namespace':ns,'name':name,'container':container,'uid':'uid-'+name,
                    'image':next(r['image'] for r in rows if r['name']==('lab-portal' if container=='portal' else name)),
                    'previous_pod_spec':{'containers':[{'name':container,'image':'old',
                        'env':[{'name':'DATABASE_URL','valueFrom':{'secretKeyRef':{'name':'db','key':'url'}}}]}]}}
            if name=='lab-policy':target['public_volume_claims']=PUBLIC
            targets.append(target)
        (path/'images.json').write_text(json.dumps(rows));(path/'public-volume-claims.json').write_text(json.dumps(PUBLIC))
        (path/'PLAN.json').write_text(json.dumps({'stage':'r31-policy-runtime-portal-images','targets':targets}))
        (path/'checks').mkdir();(path/'checks/imported.json').write_text(json.dumps({'imported':True,'count':count,'role':'control','images':[r['image'] for r in rows]}))
        return next(t for t in targets if t['name']=='lab-policy')

    def exercise(self,count=3,fail=False,phase='publish',hold=False):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory);self.fixture(path,count);calls=[]
            if hold:(path/'HOLD.json').write_text('{}')
            def mutate(target):
                calls.append(target['name'])
                if fail:raise ValueError('synthetic Policy failure')
            with patch.object(sys,'argv',['release',phase,'--bundle',str(path)]),patch.object(release,'preserved'), \
                 patch.object(release,'checked'),patch.object(release,'patch',side_effect=mutate), \
                 patch.object(release,'approved_claims',return_value=PUBLIC),patch.object(release.kubeops,'kube'),contextlib.redirect_stdout(io.StringIO()):
                if fail or count!=3 or hold:
                    with self.assertRaises(ValueError):release.main()
                else:release.main()
            return calls,(path/'checks/published.json').exists()

    def test_rollout_dependency_order(self):self.assertEqual(self.exercise(),(['lab-policy','lab-runtime','lab-portal-candidate'],True))
    def test_wrong_import_count_rejected(self):self.assertEqual(self.exercise(count=2),([],False))
    def test_policy_failure_stops_rollout(self):self.assertEqual(self.exercise(fail=True),(['lab-policy'],False))
    def test_check_has_no_writes(self):self.assertEqual(self.exercise(phase='check'),([],False))
    def test_old_hold_stops_publish(self):self.assertEqual(self.exercise(hold=True),([],False))

    def test_dry_run_changes_only_image_and_one_approval_env(self):
        with tempfile.TemporaryDirectory() as directory:
            target=self.fixture(Path(directory));previous=copy.deepcopy(target['previous_pod_spec'])
            obj={'metadata':{'uid':target['uid'],'resourceVersion':'7'},'spec':{'replicas':1,'template':{'spec':previous}}}
            with patch.object(release.kubeops,'get',return_value=obj),patch.object(release.kubeops,'kube') as kube:
                release.patch(target,dry=True)
            args=kube.call_args.args[0];self.assertIn('--dry-run=server',args)
            body=json.loads(args[args.index('-p')+1]);self.assertEqual([x['op'] for x in body],['test','replace','add'])
            env=body[2]['value'];self.assertEqual(env[0],previous['containers'][0]['env'][0])
            self.assertEqual(json.loads(env[1]['value']),PUBLIC)
            self.assertEqual(env[1]['name'],'LAB_PUBLIC_VOLUME_CLAIMS')
            self.assertEqual(target['previous_pod_spec'],previous)

    def test_unrelated_configuration_drift_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            target=self.fixture(Path(directory));current=copy.deepcopy(target['previous_pod_spec']);current['hostNetwork']=True
            obj={'metadata':{'uid':target['uid']},'spec':{'replicas':1,'template':{'spec':current}}}
            with patch.object(release.kubeops,'get',return_value=obj),self.assertRaises(ValueError):release.checked(target)

    def test_extra_owner_rejected_before_cluster_call(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory);self.fixture(path);data={**PUBLIC,'11111111-1111-4111-8111-111111111111':['models']}
            (path/'public-volume-claims.json').write_text(json.dumps(data))
            with patch.object(release.kubeops,'kube') as kube,self.assertRaises(ValueError):release.approved_claims(path)
            kube.assert_not_called()


if __name__=='__main__':unittest.main(verbosity=2)
