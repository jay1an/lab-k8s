import runpy
from pathlib import Path
from unittest.mock import patch,Mock
import unittest

app=runpy.run_path(str(Path(__file__).with_name('nextcloud-device.py')))
scope=app['apply'].__globals__


class TestDevice(unittest.TestCase):
    def test_ranges(self):
        for addr in ['192.168.1.0/24','0.0.0.0','100.64.0.1','192.168.1.205','127.0.0.1']:
            with self.assertRaises((RuntimeError,ValueError)):
                app['device_range'](addr)
        self.assertEqual(app['device_range']('192.168.1.56'),'192.168.1.56/32')

    def test_render(self):
        route=app['cloud']['gateway']['cloud_route']()
        route['match'][0]['remote_ip']={'ranges':[app['IP']+'/32']}
        deny={'match':[{'host':[app['HOST']]}],'terminal':True,
              'handle':[{'handler':'static_response','status_code':403}]}
        server={'listen':[app['IP']+':443'],'routes':[route,deny]}
        cfg={'apps':{'http':{'servers':{'private':server}}}}
        new=app['render'](cfg,'192.168.1.56')
        routes=new['apps']['http']['servers']['private']['routes']
        self.assertEqual(routes[0]['match'][0]['remote_ip']['ranges'],['192.168.1.56/32'])
        self.assertEqual(routes[1]['match'][0]['remote_ip']['ranges'],[app['IP']+'/32','192.168.1.56/32'])
        self.assertEqual(routes[2],deny)
        self.assertEqual(len(server['routes']),2)
        with self.assertRaises(RuntimeError):
            app['render'](new,'192.168.1.57')

    def test_rollback(self):
        active={'admin','student','one','two','three','four'}
        before=active.copy()
        def occ(cmd,name):
            self.assertNotIn(name,('admin','student'))
            (active.remove if cmd=='user:disable' else active.add)(name)
        switch=Mock()
        with patch.dict(scope,link={'switch':switch},occ=occ,read=lambda cmd,n:dict(enabled=n in active),
                         verify=Mock(side_effect=[None,RuntimeError('failed')])):
            with self.assertRaises(RuntimeError):
                app['apply']('old','new',['one','two','three','four'],'admin','student')
        self.assertEqual(active,before)
        self.assertEqual([c.args[0] for c in switch.call_args_list],['new','old'])


if __name__=='__main__':
    unittest.main()
