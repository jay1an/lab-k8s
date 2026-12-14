from pathlib import Path
import json
import os
import runpy
import tempfile
import unittest
from unittest.mock import patch, Mock

here = Path(__file__).resolve().parent
app = runpy.run_path(str(here/'nextcloud-https.py'))
scope = app['main'].__globals__
qa = runpy.run_path(str(here.parent/'review/r45/gateway.py'))
cloud = app['CLOUD']


class CloudTest(unittest.TestCase):
    def test_acl(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            ca = directory/'ca.pem'
            qa['openssl']('req','-x509','-nodes','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256',
                          '-subj','/CN=Local CA','-addext','basicConstraints=critical,CA:TRUE',
                          '-keyout',directory/'ca.key','-out',ca,'-days','2')
            pair = qa['issue'](directory,'cloud',[cloud])
            old = [{'match':[{'host':[host]}]} for host in qa['OLD']]
            cfg = {'apps':{'http':{'servers':{'private':{
                'listen':[qa['ADDRESS']], 'routes':old}}}}}
            with patch.dict(os.environ, SSL_CERT_FILE=str(ca)), patch.dict(
                    scope, CERT=pair['certificate'], KEY=pair['key']):
                candidate = app['config'](cfg)
            routes = candidate['apps']['http']['servers']['private']['routes']
            self.assertEqual(routes[2:], old)
            self.assertEqual(routes[0]['match'],[{'host':[cloud],'remote_ip':{'ranges':['192.168.1.205/32']}}])
            self.assertEqual(routes[1]['match'],[{'host':[cloud]}])
            self.assertEqual(routes[1]['handle'][0]['status_code'],403)
            self.assertEqual(candidate['apps']['tls']['certificates']['load_files'],[pair])

    def test_revert(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)/'previous'
            base.mkdir()
            (base/'caddy.json').write_text('{"apps":{"http":{}}}')
            current = Path(tmp)/'current'
            current.symlink_to(base)
            switch, nc, plugin = Mock(), Mock(), Mock()
            sandbox = dict(app['link'], CURRENT=current, RELEASES=Path(tmp), healthy=Mock(),
                           probe=Mock(return_value=[0,200,'ip',True]),stage=Mock(return_value='new'),switch=switch)
            with patch.dict(scope, link=sandbox, gateway=dict(app['gateway'],cert_info=Mock()),
                            nc=nc, incoming=Mock(), tls=Mock(), config=Mock(), plugin=plugin,
                            verify=Mock(side_effect=RuntimeError('bad redirect')),
                            occ=Mock(side_effect=['["localhost"]',json.dumps(['localhost',cloud])])), \
                    patch.object(type(base.stat()), 'st_uid', 0):
                with self.assertRaisesRegex(RuntimeError, 'bad redirect'):
                    app['main'](True)
            self.assertEqual([c.args[0] for c in switch.call_args_list],['new',base])
            nc.assert_called_with('unlink',app['DROP'])
            plugin.assert_not_called()


if __name__ == '__main__':
    unittest.main()
