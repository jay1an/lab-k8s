import runpy
from pathlib import Path
from unittest.mock import patch,Mock
import unittest

app=runpy.run_path(str(Path(__file__).with_name('nextcloud-access.py')))
scope=app['apply'].__globals__


import json
import os
import socket
import subprocess
import tempfile
import time

RANGES = ['192.168.1.0/24','192.168.1.205/32','100.64.0.0/10']


def fixture():
    route=app['cloud']['gateway']['cloud_route']()
    route['match'][0]['remote_ip']={'ranges':[app['IP']+'/32']}
    deny={'match':[{'host':[app['HOST']]}],'terminal':True,
          'handle':[{'handler':'static_response','status_code':403}]}
    portal={'match':[{'host':[app['CODER']],'path':['/lab','/lab/*'],
                      'remote_ip':{'ranges':RANGES.copy()}}],
            'handle':[{'handler':'reverse_proxy','upstreams':[{'dial':'127.0.0.1:1'}]}]}
    return {'apps':{'http':{'servers':{'private':{
        'listen':[app['IP']+':443'],'routes':[route,deny,portal]}}}}}


class TestAccess(unittest.TestCase):
    def test_render(self):
        cfg=fixture()
        new=app['render'](cfg)
        routes=new['apps']['http']['servers']['private']['routes']
        original=cfg['apps']['http']['servers']['private']['routes']
        self.assertEqual(routes[0]['match'][0]['remote_ip']['ranges'],RANGES)
        self.assertEqual(routes[2]['match'][0]['remote_ip']['ranges'],RANGES)
        self.assertEqual(routes[3:],original[1:])
        self.assertEqual(original[0]['match'][0]['remote_ip']['ranges'],[app['IP']+'/32'])
        with self.assertRaises(RuntimeError):
            app['render'](new)

    def test_refuse_unexpected_source(self):
        for ranges in [[],['0.0.0.0/0'],RANGES+['172.30.0.0/16'],RANGES[:2]]:
            cfg=fixture()
            cfg['apps']['http']['servers']['private']['routes'][2]['match'][0]['remote_ip']['ranges']=ranges
            with self.assertRaises(RuntimeError):
                app['render'](cfg)

    @unittest.skipUnless(os.environ.get('CADDY'),'set CADDY for loopback integration')
    def test_gateway(self):
        cfg=app['render'](fixture())
        cfg['admin']={'disabled':True}
        server=cfg['apps']['http']['servers']['private']
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        server['listen']=['127.0.0.1:'+str(port)]
        server['automatic_https']={'disable':True}
        server['routes'][2]['handle']=[{'handler':'static_response','status_code':200}]
        text=json.dumps(cfg)
        for old,new in zip(RANGES,['127.0.0.0/24','127.0.0.1/32','127.0.1.0/24']):
            text=text.replace(old,new)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'caddy.json'
            path.write_text(text)
            proc=subprocess.Popen([os.environ['CADDY'],'run','--config',path],
                env=dict(os.environ,HOME=d,XDG_CONFIG_HOME=d,XDG_DATA_HOME=d),stderr=subprocess.DEVNULL)
            try:
                time.sleep(.5)
                for src,login,direct,post,files in [('127.0.0.1',302,200,200,200),
                        ('127.0.0.2',302,302,403,200),('127.0.1.1',302,302,403,200),
                        ('127.0.2.1',403,403,403,403)]:
                    for method,uri,expected in [('GET','/login',login),('GET','/login?direct=1',direct),
                            ('POST','/login',post),('GET','/apps/files/',files)]:
                        resp=subprocess.check_output(['curl','--noproxy','*','--interface','host!'+src,
                            '-sS','-X',method,'-o','/dev/null','-H','Host: '+app['HOST'],
                            '-w','%{http_code}|%{redirect_url}',f'http://127.0.0.1:{port}'+uri],text=True)
                        self.assertEqual(int(resp[:3]),expected,(src,uri,method))
                        if expected==302:
                            self.assertTrue(resp.endswith(app['ENTRY']))
            finally:
                proc.terminate()
                proc.wait(timeout=5)

    def test_rollback(self):
        active={'admin','student','one','two','three','four'}
        before=active.copy()
        def occ(cmd,name):
            self.assertNotIn(name,('admin','student'))
            (active.remove if cmd=='user:disable' else active.add)(name)
        switch=Mock()
        with patch.dict(scope,link={'switch':switch},occ=occ,read=lambda cmd,n:dict(enabled=n in active),
                         verify=Mock(),verify_access=Mock(side_effect=RuntimeError('failed'))):
            with self.assertRaises(RuntimeError):
                app['apply']('old','new',['one','two','three','four'],'admin','student')
        self.assertEqual(active,before)
        self.assertEqual([c.args[0] for c in switch.call_args_list],['new','old'])


if __name__=='__main__':
    unittest.main()
