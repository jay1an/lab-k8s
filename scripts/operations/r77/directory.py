"""Stage the dedicated lab realm client, then allow the verified OIDC provider
to create default Coder members. Never create a student as a rollout probe.
"""
import argparse
import base64
import fcntl
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
OPS = HERE.parent
ROOT = OPS.parents[1]
STATE = ROOT / 'target/r77-operator'
SAVED = STATE/'login.json'
sys.path[:0] = [str(HERE),str(OPS/'r71'),str(OPS)]
from keycloak_admin import admin_api as admin
import admission
import authority
import login
from mounts import ACCOUNT, LABELS, network
from release_bundle import k, context, current, deploy, require


def read_object(kind, ns):
    raw = k('-n',ns,'get',kind,ACCOUNT,'--ignore-not-found','-o','json')
    return json.loads(raw) if raw else None


def network_access(action):
    for rule in network():
        ns = rule['metadata']['namespace']
        live = read_object('networkpolicy',ns)
        if not live:
            require(action in ('check','stage'), 'member network policy not staged')
            live = json.loads(k('create','--dry-run='+('server' if action=='check' else 'none'),
                                '-o','json','-f','-',obj=rule))
        require(live['metadata']['labels']==LABELS and live['spec']==rule['spec'], 'unexpected directory network policy')


def identity_secret(api, create):
    value = authority.provisioner(api, create=create)
    contents = {'client-secret': value, **authority.groups(api)}
    body = dict(apiVersion='v1',kind='Secret',type='Opaque',
                metadata=dict(name=ACCOUNT,namespace='lab-policy',labels=LABELS),
                data={k:base64.b64encode(v.encode()).decode() for k,v in contents.items()})
    live = read_object('secret','lab-policy')
    if not live:
        require(create, 'provisioner credential not staged')
        # Only stdin. Do not use apply, which retains an extra annotation.
        k('create','-f','-',obj=body)
        live = read_object('secret','lab-policy')
    require(live and live['metadata']['labels']==LABELS and live['data']==body['data']
            and live['type']=='Opaque', 'unexpected directory credential')
    return value


def probe(value):
    """Prove that the scoped client, not the operator, can query both lab groups."""
    ip = admission.get('svc','keycloak','-n','lab-idp-candidate')['spec']['clusterIP']
    conn = http.client.HTTPConnection(ip,8080,timeout=10)
    try:
        conn.request('POST','/realms/lab-candidate/protocol/openid-connect/token',
                     urlencode(dict(client_id=authority.CLIENT,client_secret=value,grant_type='client_credentials')),
                     {'Content-Type':'application/x-www-form-urlencoded'})
        response = conn.getresponse()
        require(response.status==200,'member client authentication failed')
        token = json.load(response)['access_token']
        headers = {'Authorization':'Bearer '+token}
        conn.request('GET',authority.REALM+'/groups?max=1000',headers=headers)
        response = conn.getresponse()
        require(response.status==200,'directory group check failed')
        paths = {g['path'] for g in json.load(response)}
        require(set(authority.GROUP.values())<=paths,'academic group check failed')
        conn.request('GET',authority.REALM+'/users?max=1',headers=headers)
        response = conn.getresponse()
        require(response.status==200 and len(json.load(response))==1,'directory member check failed')
    finally:
        conn.close()
    print('PASS dedicated directory client, role mapping and workload network rules')


def saved_login(api):
    if SAVED.exists():
        prior = json.loads(SAVED.read_text())
        if 'recovery' in prior:
            return prior
        # Older snapshots only covered labels and permissions. The first
        # release did not write resetPasswordAllowed. Check before extending it.
        live = login.before(api)
        require(live['permissions'] == login.HIDDEN and live['recovery'] is True and all(
            live['labels'][lang] == prior['labels'][lang] | values
            for lang, values in login.INITIAL.items()), 'review previous login snapshot')
        prior['recovery'] = live['recovery']
    else:
        prior = login.before(api)
        require(prior['permissions']==dict(view=['admin','user'],edit=['admin','user']),
                'unexpected identity profile or missing rollback metadata')
    temporary = STATE/'pending.json'
    temporary.write_text(json.dumps(prior))
    temporary.replace(SAVED)
    return prior


def smoke():
    from r71.rollout_tools import services
    service = services()
    with service.tpl.w.login(service.tpl.w.a) as session:
        me = service.p.identity.api(session, service.p.platform+'/me')['subject']
        require(me['coder_user_id']==service.owner and not me['is_admin'],'unexpected QA identity')
    print('PASS existing OIDC user and unchanged portal identity')


def switch(before, api, *, enable):
    original = saved_login(api)
    users = admission.roster(api,strict=True)
    baseline = admission.stable_workspaces()
    candidate = admission.setting(before,enable)
    deploy(admission.CODER,'coder',before,candidate,None,dry=True)

    def verify():
        now = admin()
        require(admission.coder_flags(current(admission.CODER,'coder'))==enable,'login settings changed')
        require(users==admission.roster(now,strict=True),'existing users changed')
        smoke()
        require(baseline==admission.stable_workspaces(),'workspace list or active pods changed')

    try:
        if enable:
            login.configure(api,original)
        if before!=candidate:
            deploy(admission.CODER,'coder',before,candidate,verify)
        else:
            verify()
    except BaseException:
        if enable and current(admission.CODER,'coder')==before and not admission.coder_flags(before):
            login.restore(admin(),original)
        raise
    if not enable:
        login.restore(admin(),original)
    print('PASS sign-in switch, existing users and running workspace identities retained')


def run(action):
    require(k('config','current-context')==context,'unexpected cluster context')
    template = current(admission.CODER,'coder')
    enabled = admission.coder_flags(template)
    api = admin()
    admission.enrollment_boundary(api)
    authority.groups(api)
    network_access(action)
    if action=='check':
        admission.roster(api,strict=not enabled)
        admission.stable_workspaces()
        deploy(admission.CODER,'coder',template,admission.setting(template,True),None,dry=True)
        print('PASS directory preflight. No service changes.')
        return
    if action=='stage':
        require(not enabled,'already enabled')
        admission.roster(api,strict=True)
        saved_login(api)
    probe(identity_secret(api,action=='stage'))
    if action=='stage':
        print('PASS staged, no Coder or login setting changed')
    elif action=='verify':
        require(enabled,'OIDC first sign-in is disabled')
        login.check(api)
        admission.roster(api)
        smoke()
    elif action=='enable':
        if enabled:
            original = saved_login(api)
            before = login.before(api)
            require(before['permissions'] == login.HIDDEN, 'unexpected profile, verify before updating')
            try:
                login.configure(api, original)
                smoke()
            except BaseException:
                login.restore(admin(), before)
                raise
            print('PASS existing login updated without changing Coder')
            return
        subprocess.run([sys.executable, '-IB', OPS/'platform-backup/check.py'], check=True, timeout=110)
        switch(template,admin(),enable=True)
    else:
        from r71 import service_state as backend
        require(backend.step(backend.both())=='personal','roll back the portal and Policy first')
        # Never strand a member awaiting their first login.
        require(SAVED.exists(),'no login backup')
        switch(template,admin(),enable=False)


if __name__=='__main__':
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('check','stage','enable','verify','rollback'))
    action = parser.parse_args().action
    STATE.mkdir(parents=True,exist_ok=True)
    with (STATE/'admission.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run(action)
