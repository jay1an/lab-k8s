"""Prepare an inactive 02 service, production pod template and isolated protocol tests."""
import copy
import hashlib
import json
from pathlib import Path
import runpy
import secrets
import subprocess
import time

here = Path(__file__).resolve().parent
trial = runpy.run_path(str(here/'cloud_kube_trial.py'))
c, web, k, check = (trial[key] for key in ('cluster','web','k','check'))
ns = c['ns']
labels = {'app':'nextcloud'}
claim = 'lab-cloud-live-data-02'
db_start = """set -eu
test -s /trial/data/PG_VERSION
test "$(cat /trial/data/PG_VERSION)" = 16
exec postgres -D /trial/data -k /trial/socket -c listen_addresses='' -c shared_buffers=64MB
"""
initialize = """set -eu
umask 077
test ! -e /trial/data
initdb -U postgres -D /trial/data --auth-local=peer --auth-host=reject --no-locale -E UTF8 >/dev/null
cat >/trial/data/pg_hba.conf <<'END'
local all postgres peer
local nextcloud cloud_owner trust
local all all reject
END
export PGHOST=/trial/socket PGUSER=postgres PGDATABASE=postgres
pg_ctl -D /trial/data -o "-k /trial/socket -c listen_addresses='' -c shared_buffers=64MB" -w start >/dev/null
trap 'pg_ctl -D /trial/data -m fast -w stop >/dev/null' EXIT
psql -XAtw -v ON_ERROR_STOP=1 -c 'CREATE ROLE cloud_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION'
createdb --owner=cloud_owner nextcloud
"""
restore = initialize + """pg_restore --exit-on-error --no-owner --no-privileges -w -U cloud_owner -d nextcloud /trial/input
"""
config = """<?php
$CONFIG = ['dbtype'=>'pgsql', 'dbhost'=>'/trial/socket', 'dbport'=>'5432',
 'dbname'=>'nextcloud', 'dbuser'=>'cloud_owner', 'dbpassword'=>'',
 'datadirectory'=>'/archive-store/nextcloud-data', 'filelocking.enabled'=>true];
""" + web['cache_config']
proxy = web['proxy_conf'].replace('listen 127.0.0.1:8080;', '''listen 8080;
    client_max_body_size 0;
    client_body_timeout 300s;
    proxy_http_version 1.1;
    proxy_request_buffering off;
    proxy_buffering off;
    proxy_read_timeout 3600s;
    proxy_send_timeout 3600s;''')
proxy = proxy.replace('access_log off;', '''log_format status_only '$status $request_method';
  access_log /dev/stdout status_only;''').replace('error_log stderr warn;', 'error_log stderr crit;')
check('client_max_body_size 0;' in proxy,'proxy template changed')


# Match the source PHP settings for ordinary forms. Library uploads send
# individual 5 MiB requests regardless of the declared size of the file.
apache = web['apache_conf'] + """LimitRequestBody 0
php_admin_value memory_limit 1G
php_admin_value upload_max_filesize 20G
php_admin_value post_max_size 20G
"""


def candidate_apache(roles):
    command = roles['app']['command']
    check(command[-1].count(web['apache_conf']) == 1, 'unexpected Apache template')
    command[-1] = command[-1].replace(web['apache_conf'], apache)


def persistence(role):
    if role in ('db','app'):
        return trial['state_volume'](role)[0]
    if role=='data':
        return claim
    return c['volume'](role)[0]


def volume(key, role, ro=False):
    return dict(name=key,persistentVolumeClaim={'claimName':persistence(role),'readOnly':ro})


def mount(key, dest, ro=False):
    return dict(name=key,mountPath=dest,readOnly=ro)


def production():
    spec = trial['pod_spec']('cloud',True)['spec']
    spec.pop('activeDeadlineSeconds')
    spec.update(restartPolicy='Always',terminationGracePeriodSeconds=90)
    spec['volumes']=[v for v in spec['volumes'] if v['name'] not in ('html','store','db')]
    spec['volumes'] += [volume('html','app'),volume('db','db'),volume('store','data'),
                        volume('archive','archive',True)]
    roles = {r['name']:r for r in spec['containers']}
    db = roles['db']
    db['command'][-1] = db_start
    db['readinessProbe']={'exec':{'command':['pg_isready','-h','/trial/socket','-U','postgres']},'periodSeconds':5}
    app = roles['app']
    app['volumeMounts'] = [v for v in app['volumeMounts'] if v['name']!='store']+[
        mount('store','/archive-store/nextcloud-data'),mount('archive','/archive-ro',True)]
    app['env']=[{'name':'PGHOST','value':'/trial/socket'}]
    app['command'][-1] = """set -eu
for path in /archive-store/nextcloud-data /archive-ro /models /datasets; do
  awk -v p="$path" '$5 == p && / - nfs4 / {found=1} END {exit !found}' /proc/self/mountinfo
done
test -w /archive-store/nextcloud-data
test -f /archive-store/nextcloud-data/.ncdata || test -f /archive-store/nextcloud-data/.ocdata
test -f /var/www/html/config/config.php
test -f /var/www/html/config/zzzzzz-lab-runtime.config.php
cat >/tmp/apache.conf <<'END'
"""+apache+"END\nexec /usr/sbin/apache2 -DFOREGROUND -f /tmp/apache.conf"
    app['readinessProbe']={'exec':{'command':['php','-r',
        """$c=curl_init('http://127.0.0.1:8081/status.php');
curl_setopt_array($c,[CURLOPT_HTTPHEADER=>['Host: cloud.lab.apple1ab.site'],CURLOPT_RETURNTRANSFER=>true,CURLOPT_TIMEOUT=>4]);
$s=json_decode(curl_exec($c)?:'{}',true);
exit(!empty($s['installed']) && empty($s['maintenance']) && empty($s['needsDbUpgrade']) ? 0 : 1);"""]},
        'timeoutSeconds':6,'periodSeconds':10}
    roles['web']['command'][-1]="cat >/tmp/nginx.conf <<'END'\n"+proxy+"END\nexec nginx -c /tmp/nginx.conf"
    roles['web']['readinessProbe']={'tcpSocket':{'port':8080},'periodSeconds':5}
    roles['redis']['readinessProbe']={'exec':{'command':['redis-cli','ping']},'periodSeconds':5}
    for role in ('app','web'):
        for v in spec['volumes']:
            if v['name']==role+'-tmp':
                v['emptyDir']={'sizeLimit':'2Gi'}
    return {'apiVersion':'apps/v1','kind':'StatefulSet','metadata':{'name':'cloud','labels':c['owner']},
        'spec':{'serviceName':'cloud','replicas':0,'updateStrategy':{'type':'OnDelete'},
                'selector':{'matchLabels':labels},'template':{'metadata':{'labels':labels},'spec':spec}}}


def service():
    obj = {'apiVersion':'v1','kind':'Service','metadata':{'name':'cloud','labels':c['owner']},
           'spec':{'type':'ClusterIP','selector':labels,'ports':[{'port':8080,'targetPort':8080}]}}
    raw = k('get','service','cloud','--ignore-not-found','-o','json')
    if not raw:
        raw = k('create','-f','-','-o','json',stdin=json.dumps(obj))
    state = json.loads(raw)
    spec = state['spec']
    check(c['owner'].items()<=state['metadata'].get('labels',{}).items() and
          spec['type']=='ClusterIP' and spec['selector']==labels and not spec.get('externalIPs')
          and len(spec['ports'])==1 and spec['ports'][0]['port']==spec['ports'][0]['targetPort']==8080,
          'unexpected service')
    return spec['clusterIP']+':8080'


def route(cfg,endpoint):
    new=copy.deepcopy(cfg)
    server,=[v for v in new['apps']['http']['servers'].values() if v.get('listen')==['192.168.1.205:443']]
    candidates=[]
    for r in server['routes']:
        if any(m.get('host')==[web['host']] for m in r.get('match',[])):
            for h in r.get('handle',[]):
                if h.get('handler')=='reverse_proxy':
                    candidates.append(h)
    check(len(candidates)==1 and candidates[0].get('upstreams')==[{'dial':'192.168.1.205:8080'}],
          'gateway upstream changed')
    candidates[0]['upstreams'][0]['dial']=endpoint
    return new


def standby():
    for role in ('app','db'):
        name,pv,pvc=trial['state_volume'](role)
        c['ensure']('PersistentVolume',name,pv)
        c['ensure']('PersistentVolumeClaim',name,pvc)
    path=json.loads(k('get','networkpolicy','cloud-paths','-o','json'))['spec']
    path['podSelector']={'matchLabels':labels}
    c['ensure']('NetworkPolicy','cloud-live',path,'networking.k8s.io/v1')
    obj=production()
    existing=k('get','sts','cloud','--ignore-not-found','-o','json')
    if existing:
        current=json.loads(existing)
        check(current['spec']['replicas']==0 and current['metadata']['labels']==c['owner'],
              'existing workload is active or unmanaged')
    if not existing:
        k('create','-f','-','--dry-run=server',stdin=json.dumps(obj))
    endpoint=service()
    check(not k('get','pod','-l','app=nextcloud','-o','name'),'unexpected live endpoints')
    print('PASS inactive ClusterIP',endpoint,'and StatefulSet server validation',flush=True)
    return endpoint


def fixture():
    name='cloud-protocol-'+secrets.token_hex(4)
    spec=trial['pod_spec'](name,False)
    roles={x['name']:x for x in spec['spec']['containers']}
    candidate_apache(roles)
    roles['db']['command'][-1]="(\n"+initialize+")\n"+'\n'+db_start
    roles['web']['command'][-1]="cat >/tmp/nginx.conf <<'END'\n"+proxy+"END\nexec nginx -c /tmp/nginx.conf"
    php=b"""<?php
$ds='pgsql:host=/trial/socket;dbname=nextcloud';
$db=new PDO($ds,'cloud_owner','');
$super=$db->query("select rolsuper::int from pg_roles where rolname=current_user")->fetchColumn();
try { new PDO($ds,'postgres',''); exit('unexpected'); } catch (PDOException $e) {}
echo json_encode([(int)$super,hash_file('sha256','php://input')]);
"""
    k('create','-f','-',stdin=json.dumps(spec))
    try:
        k('wait','--for=condition=Ready','pod/'+name,'--timeout=60s')
        trial['execute'](name,'app',['sh','-ec','cat > /var/www/html/probe.php && touch /tmp/start'],php)
        with trial['forward'](name) as connect:
            for size in (0,5*1024**2,32*1024**2,65*1024**2):
                payload=b'a'*size
                for attempt in range(15):
                    conn=connect()
                    try:
                        conn.request('POST','/probe.php',body=payload,headers={'Host':web['host'],
                                     'Content-Type':'application/octet-stream'})
                        response=conn.getresponse()
                        data=response.read()
                        if response.status==200 and data.startswith(b'['):
                            break
                    except OSError:
                        pass
                    finally:
                        conn.close()
                    if size:
                        raise RuntimeError('chunk rejected')
                    time.sleep(1)
                else:
                    raise RuntimeError('database or proxy failed')
                check(json.loads(data)==[0,hashlib.sha256(payload).hexdigest()],'unexpected PHP response')
                print('PASS non-admin PostgreSQL role, admin denied, HTTP body bytes',size,flush=True)
    finally:
        k('delete','pod',name,'--timeout=120s')


if __name__=='__main__':
    c['setup']()
    standby()
    fixture()
