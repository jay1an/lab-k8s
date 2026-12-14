import base64
import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import json

pilot=runpy.run_path(str(Path(__file__).with_name('nextcloud-pilot.py')))
scope=pilot['enable'].__globals__


class Pilot(unittest.TestCase):
    def test_mount_limits(self):
        for users,groups in [([],[]),(['subject'],[]),([],['students'])]:
            with self.assertRaises(RuntimeError):
                pilot['mount_check']([dict(mount_id=1,applicable_users=users,applicable_groups=groups,
                                           options={})],'subject','students')
        pilot['mount_check']([dict(mount_id=1,applicable_users=['legacy'],applicable_groups=[],
                                   options={})],'subject','students')

    def test_revoke_on_unexpected_role(self):
        account={'idp_user_id':'sub','username':'member','email':'m@example.invalid'}
        callback=pilot['NC']+'/apps/user_oidc/code'
        client={'id':'client','enabled':True,'publicClient':False,'redirectUris':[callback],
                'attributes':{'pkce.code.challenge.method':'S256'}}
        api=Mock(return_value=client)
        login=Mock(side_effect=[None,{'id':pilot['mapped'](1,'sub'),'groups':['admin']}])
        with patch.dict(scope,login=login,read=Mock(return_value=[])):
            with self.assertRaisesRegex(RuntimeError,'identity or group'):
                pilot['enable'](api,client,{'id':'students'},account,1,callback)
        rollback,remove=api.call_args_list[-2:]
        self.assertEqual(json.loads(rollback.args[2]),{'enabled':False,'redirectUris':[]})
        self.assertEqual(remove.args,('DELETE',pilot['REALM']+'/users/sub/groups/students'))

    def test_advertised_entry(self):
        entry='/index.php/apps/user_oidc/login/12'
        state=base64.b64encode(json.dumps({'href':entry}).encode()).decode()
        page=f'<input id="initial-state-core-login" value="{state}">'
        self.assertEqual(pilot['advertised'](page,12),entry)
        self.assertIsNone(pilot['advertised'](page,1))

    def test_discovery_failure_is_not_missing_route(self):
        page=Mock(status_code=200,text='<a href="/index.php/apps/user_oidc/login/1">')
        error=Mock(status_code=404,text='Could not reach the OpenID Connect provider.',
                   headers={'X-Request-ID':'testrequest'})
        req=Mock(side_effect=[page,error])
        diag=Mock()
        with patch.dict(scope,request=req,diagnose=diag):
            with self.assertRaisesRegex(RuntimeError,'OIDC redirect unavailable'):
                pilot['begin'](Mock(),1)
        self.assertEqual(req.call_args.args[1],pilot['NC']+'/index.php/apps/user_oidc/login/1')
        diag.assert_called_once_with(1,[('discovery-unreachable','testrequest')])

    def test_direct_gate(self):
        ok = dict(status=200,issuer=1)
        self.assertFalse(pilot['needs_direct'](ok))
        base = dict(local=1,curl=7,nc_proxy=0,env_proxy=1,gateway=1,direct_issuer=1)
        self.assertTrue(pilot['needs_direct'](base))
        self.assertTrue(pilot['needs_direct'](dict(base,env_proxy=0,nc_proxy=1)))
        for k in ('local','gateway','direct_issuer','env_proxy','curl'):
            with self.subTest(k=k), self.assertRaises(RuntimeError):
                pilot['needs_direct'](dict(base,**{k:0}))

    def test_preserve_exclusions(self):
        config=pilot['direct_config'](dict(next_index=3))
        self.assertIn(b"[3 => '.apple1ab.site']",config)
        self.assertNotIn(b'__EXCLUSIONS__',config)
        with self.assertRaises(RuntimeError):
            pilot['direct_config'](dict(next_index=-1))

    def test_csv_exclusions_are_data(self):
        existing="localhost,internal.test,quote'and$"
        config=pilot['direct_config'](dict(next_index=3,csv=existing))
        self.assertNotIn(existing.encode(),config)
        self.assertIn(base64.b64encode(existing.encode()),config)
        self.assertIn(b"['.apple1ab.site']",config)

    def test_issuer_guard(self):
        response=Mock(status_code=302,is_redirect=True,headers={'Location':'https://other.invalid/'})
        with patch.dict(scope,request=Mock(return_value=response)):
            with self.assertRaisesRegex(RuntimeError,'Keycloak redirect'):
                pilot['begin'](Mock(),1)


if __name__=='__main__':
    unittest.main()
