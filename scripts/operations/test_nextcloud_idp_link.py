import copy
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

link = runpy.run_path(str(Path(__file__).with_name('nextcloud-idp-link.py')))
scope = link['main'].__globals__
IP = '172.30.11.9'
TEXT = 'services:\n  app:\n    image: nextcloud\n  cron:\n    image: nextcloud\n'


def gateway():
    routes = []
    for method, paths in link['PATHS'].items():
        routes.append({'match':[{'method':[method], 'host':[link['HOST']], 'path':paths,
                                 'remote_ip':{'ranges':['172.20.242.0/26']}}],
                       'handle':[{'handler':'reverse_proxy'}], 'terminal':True})
    routes.append({'handle':[{'handler':'static_response','status_code':403}]})
    return {'apps':{'http':{'servers':{'private':{'listen':['192.168.1.205:443'],'routes':routes}}}}}


class LinkTest(unittest.TestCase):
    def test_scope(self):
        cfg = gateway()
        saved = copy.deepcopy(cfg)
        new = link['render'](cfg, IP)
        self.assertEqual(saved, cfg)
        routes = new['apps']['http']['servers']['private']['routes']
        self.assertEqual(len(routes), 5)
        for r in routes[:2]:
            self.assertEqual(r['match'][0]['remote_ip']['ranges'], [IP+'/32'])
        with self.assertRaises(RuntimeError):
            link['render'](new, IP)
        with self.assertRaises(RuntimeError):
            link['render'](cfg, '172.20.242.1')

    def test_compose(self):
        new = link['compose_change'](TEXT)
        self.assertEqual(new.count('extra_hosts'), 1)
        with self.assertRaises(RuntimeError):
            link['compose_change'](new)

    def simulate(self, failure):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            base = root/'base'
            base.mkdir()
            current = root/'current'
            current.symlink_to(base)
            (base/'caddy.json').write_text(json.dumps(gateway()))
            compose = root/'compose.yml'
            compose.write_text(TEXT)
            compose.chmod(0o600)
            dest = root/'new'
            switches = []
            dns = [6,0,'',False]
            good = [0,200,IP,True]
            bad = [0,403,IP,False]
            answers = iter([bad,dns,bad if failure=='gateway' else good,
                            dns if failure=='dns' else good])
            def run(*args):
                if args[:2]==('docker','inspect'):
                    if 'Labels' in args[3]:
                        return 'app '+str(compose)
                    return json.dumps({'net':{'IPAddress':IP}})
                if args[:2]==('docker','compose'):
                    return link['run'](*args)
                return ''
            with patch.dict(scope, CURRENT=current, RELEASES=root, COMPOSE=compose, healthy=lambda:None,
                            stage=lambda *_:dest, switch=switches.append, run=run, probe=lambda _:next(answers)), \
                    patch('os.chown'), patch.object(type(base.stat()), 'st_uid', 0):
                if failure:
                    with self.assertRaisesRegex(RuntimeError,'Gateway did not|Normal resolution'):
                        link['main'](True)
                    self.assertEqual(compose.read_text(),TEXT)
                    self.assertEqual(switches,[dest,base])
                else:
                    link['main'](True)
                    self.assertIn('extra_hosts',compose.read_text())
                    self.assertEqual(switches,[dest])

    def test_flow(self):
        for failure in ('gateway','dns',None):
            with self.subTest(failure=failure):
                self.simulate(failure)


if __name__ == '__main__':
    unittest.main()
