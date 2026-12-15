import copy
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import unittest
from urllib.parse import parse_qs

h=runpy.run_path(str(Path(__file__).with_name('cloud_handoff.py')))
r=h['release']
jobs=h['jobs']


class Handoff(unittest.TestCase):
    def test_route(self):
        route={'match':[{'host':[r['web']['host']],'remote_ip':{'ranges':['192.168.1.0/24']}}],
               'handle':[{'handler':'reverse_proxy','upstreams':[{'dial':'192.168.1.205:8080'}]}]}
        config={'apps':{'http':{'servers':{'s':{'listen':['192.168.1.205:443'],'routes':[route]}}}}}
        original=copy.deepcopy(config)
        candidate=r['route'](config,'172.21.145.177:8080')
        self.assertEqual(config,original)
        self.assertEqual(json.dumps(candidate),json.dumps(config).replace('192.168.1.205:8080','172.21.145.177:8080'))
        with self.assertRaises(RuntimeError):
            r['route'](candidate,'172.21.145.177:8080')

    def test_job_targets(self):
        lines=['docker exec -u www-data ra-app php occ groupfolders:scan 2',
               'docker exec -u 99 ra-app php /var/www/html/occ groupfolders:list --output=json',
               'docker exec -u www-data ra-app php occ files:scan --path="$x"']
        original='\n'.join(lines)
        patched=jobs['archive_watch'](original)
        self.assertEqual(patched.count('cloud-0'),3)
        self.assertIn('--path="$x"',patched)
        with self.assertRaises(RuntimeError):
            jobs['archive_watch'](lines[0])
        cron=jobs['cron']('*/5 * * * * root docker exec -u www-data ra-app php /var/www/html/cron.php >/dev/null 2>&1')
        self.assertIn('cloud-0 -c app',cron)
        text=(Path(__file__).resolve().parents[1]/'nextcloud-library-auto.py').read_text()
        patched=jobs['operator'](text)
        self.assertNotIn('/usr/bin/docker',patched)
        self.assertIn('/proc/self/mountinfo',patched)
        self.assertIn('192.168.1.201:/nas/research-archive/nextcloud-data',patched)

    def test_upload_roundtrip(self):
        checks=[]
        def fetch(path,method,headers,body):
            self.assertEqual(method,'POST')
            self.assertEqual(headers['requesttoken'],'csrf')
            self.assertTrue(path.startswith('/apps/lab_library/api/'))
            if path.endswith('/init'):
                checks.append([parse_qs(body.decode()),bytearray()])
                data={'job_id':'a'*32,'chunk_size':5242880}
            elif '/chunk?' in path:
                checks[-1][1].extend(body)
                data={}
                if len(body)==13 and 'index=209716' in path:
                    data={'received':1,'chunks':209717}
            else:
                form,content=checks[-1]
                self.assertEqual(hashlib.sha256(content).hexdigest(),form['sha256'][0])
                data={'status':'ready'}
            return 200,'',json.dumps(data)
        h['upload'](fetch,'csrf')
        self.assertEqual([x[0]['library'][0] for x in checks],['datasets','models']*2)
        for form,body in checks[:2]:
            self.assertGreater(int(form['size'][0]),2**40)
            self.assertEqual(len(body),13)

    def test_cannot_run_upload_probe_on_live_data(self):
        pod=r['trial']['pod_spec']('test',True)
        h['prepare_trial'](pod)
        for container in pod['spec']['containers']:
            subprocess.run(['sh','-n'],input=container['command'][-1].encode(),check=True)
        pod['spec']['volumes'].append({'name':'store','persistentVolumeClaim':{'claimName':'other'}})
        with self.assertRaises(RuntimeError):
            h['prepare_trial'](pod)

    def test_release(self):
        obj=r['production']()
        self.assertEqual(obj['spec']['replicas'],0)
        pod=obj['spec']['template']['spec']
        self.assertFalse(pod['automountServiceAccountToken'])
        self.assertEqual(pod['restartPolicy'],'Always')
        claims={v['name']:v['persistentVolumeClaim'] for v in pod['volumes'] if 'persistentVolumeClaim' in v}
        for name in ('archive','datasets','models'):
            self.assertTrue(claims[name]['readOnly'])
        self.assertEqual(claims['store']['claimName'],'lab-cloud-live-data-02')
        self.assertIn('NOSUPERUSER',r['initialize'])
        self.assertIn('local all postgres peer',r['initialize'])
        for container in pod['containers']:
            self.assertIn('readinessProbe',container)
            subprocess.run(['sh','-n'],input=container['command'][-1].encode(),check=True)

class UploadSettings(unittest.TestCase):
    def test_size_and_rollback(self):
        u=runpy.run_path(str(Path(__file__).with_name('cloud_uploads.py')))
        record={'chunk_size':'5242880'}
        writes=[]
        def occ(action,app,*args):
            if action=='config:list':
                return json.dumps({'apps':{app:record}})
            writes.append(action)
            if action=='config:app:delete':
                record.pop(args[0])
            else:
                record[args[0]]=args[1].split('=')[1]
                if fail and record[args[0]]==u['maximum']:
                    raise RuntimeError('injected failure')
        fail=True
        with self.assertRaises(RuntimeError):
            u['configure'](occ)
        self.assertNotIn(u['key'],record)
        record[u['key']]='3000'
        with self.assertRaises(RuntimeError):
            u['configure'](occ)
        self.assertEqual(record[u['key']],'3000')
        fail=False
        u['configure'](occ)
        writes.clear()
        u['configure'](occ)
        self.assertEqual(writes,[])
        self.assertEqual(record[u['key']],str(2**63-1))
        self.assertIn('client_max_body_size 0;',r['proxy'])
        self.assertIn('LimitRequestBody 0',r['apache'])
