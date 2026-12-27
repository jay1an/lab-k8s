"""Reconcile only the two known Coder member subjects with ordinary cloud access."""
import argparse
import json
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
from keycloak_admin import admin_api
from member_contract import REALM as realm


def require(condition):
    if not condition:
        raise SystemExit('Identity or group baseline changed. Review required.')


def main(apply):
    accounts = json.loads((here.parents[1]/'target/prepare-home-r22f/private/accounts.json').read_text())['accounts']
    require(sorted(a['username'] for a in accounts)==['r22a','r22b'])
    api = admin_api()
    client, = api('GET',realm+'/clients?clientId=nextcloud')
    require(client['enabled'] and client['redirectUris']==['https://cloud.lab.apple1ab.site/apps/user_oidc/code'])
    group, = [g for g in api('GET',realm+'/groups') if g['path']=='/lab-students']
    pending = []
    for account in accounts:
        path = realm+'/users/'+account['idp_user_id']
        user = api('GET',path)
        require(not account['is_admin'] and user['enabled'] and user['emailVerified']
                and user['id']==account['idp_user_id'] and user['username']==account['username']
                and user['email']==account['email'])
        groups = {g['id'] for g in api('GET',path+'/groups')}
        require(groups <= {group['id']})
        if not groups:
            pending.append((path,account['username']))
    print('pending ordinary members:',[name for _,name in pending])
    if apply:
        for path,name in pending:
            api('PUT',path+'/groups/'+group['id'])
            require([g['id'] for g in api('GET',path+'/groups')]==[group['id']])
            print(name,'student membership verified')


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    main(parser.parse_args().apply)
