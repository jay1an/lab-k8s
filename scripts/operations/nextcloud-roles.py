"""Verify the R45 teacher and grant only the named lab administrator Nextcloud admin rights."""
import argparse
import json
from pathlib import Path
import runpy

here=Path(__file__).resolve().parent
pilot=runpy.run_path(str(here/'nextcloud-pilot.py'))
check,read,occ=pilot['check'],pilot['read'],pilot['occ']
private=here.parents[1]/'target/r45-teacher/private'
LIB='lab-library-admins'
ADMIN={'admin',LIB}
TEACHER=pilot['mapped'](1,'/lab-teachers')


def verify_subject(api,name,file,expected):
    data=json.loads((private/file).read_text())
    path=pilot['REALM']+'/users/'+data['idp_user_id']
    user=api('GET',path)
    check(user['username']==name==data['username'] and user['enabled'] and user['emailVerified']
          and user['id']==data['idp_user_id'],'Unexpected Keycloak identity')
    check({g['path'] for g in api('GET',path+'/groups')}==expected,'Unexpected Keycloak groups')
    uid=pilot['mapped'](1,user['id'])
    current=read('user:info',uid)
    check(current['enabled'] and current['user_id']==uid and current['backend']=='user_oidc',
          'Wrong Nextcloud account backend')
    groups=set(current['groups'])
    check(TEACHER in groups and groups <= ({TEACHER}|(ADMIN if name=='r8-admin' else set())),
          'Unexpected Nextcloud role')
    return uid,groups


def grant(uid,teacher,groups):
    added=[]
    try:
        if LIB not in read('group:list','--limit=1000'):
            occ('group:add',LIB)
        for role in (LIB,'admin'):
            if role not in groups:
                occ('group:adduser',role,uid)
                added.append(role)
        check(set(read('user:info',uid)['groups'])=={TEACHER}|ADMIN,'Administrator role check failed')
        check(set(read('user:info',teacher)['groups'])=={TEACHER},'Teacher role check failed')
    except BaseException:
        for role in reversed(added):
            occ('group:removeuser',role,uid)
        raise


def main(apply):
    api=pilot['kc']['admin_api']()
    provider,=read('user_oidc:provider')
    check(provider['id']==1 and provider['clientId']=='nextcloud' and
          provider['discoveryEndpoint']==pilot['ISS']+'/.well-known/openid-configuration',
          'Unexpected provider')
    teacher,_=verify_subject(api,'r45-teacher','teacher.json',{'/lab-teachers'})
    uid,groups=verify_subject(api,'r8-admin','admin-binding.json',
                             {'/lab-teachers','/lab-library-admins','/lab-nextcloud-admins'})
    check(uid!=teacher,'Unexpected identity overlap')
    print('Verified distinct teacher and administrator identities',flush=True)
    if apply:
        grant(uid,teacher,groups)
        print('PASS: r8-admin is Nextcloud administrator and library manager; r45-teacher remains teacher only.',flush=True)
    print('Starting read-only archive and NAS inventory',flush=True)
    runpy.run_path(str(here/'nextcloud-storage-inventory.py'))['main']()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    try:
        main(parser.parse_args().apply)
    except Exception as exc:
        raise SystemExit(str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__+' (details suppressed)') from None
