"""Remove only byte-identical Nextcloud 34.0.6 stock examples via conditional DAV."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import socket
from urllib.parse import quote

here = Path(__file__).resolve().parent
v = runpy.run_path(str(here/'nextcloud-library-verify.py'))
pilot, check, nc = v['pilot'], v['check'], v['nc']
data = Path('/mnt/nas/research-archive/nextcloud-data')


def samples():
    raw = (here/'nextcloud-skeleton-34.0.6.json').read_bytes()
    check(hashlib.sha256(raw).hexdigest()=='cc355a9c9d491d72b2e6ca93d854d6b55b2a77cff9866ca51e45f3def490ad8f',
          'Unexpected stock manifest')
    for name,(size,digest) in json.loads(raw).items():
        yield name.replace('Templates/','模板/'),size,digest


def matches(path, size, digest):
    return (path.is_file() and path.resolve()==path and path.stat().st_size==size and
            hashlib.sha256(path.read_bytes()).hexdigest()==digest)


def main(apply):
    check(os.getuid()!=0,'Run as control operator')
    socket.getaddrinfo = pilot['resolve']
    test = json.loads(pilot['ACCOUNT'].read_text())
    check(test['username']==pilot['PILOT_NAME'],'Unexpected test account')
    users = [(test,{v['student']}),*v['accounts']()]
    for account,roles in users:
        uid = pilot['mapped'](1,account['idp_user_id'])
        root = data/uid/'files'
        check(root.is_dir() and root.resolve()==root,'Unexpected home')
        targets = []
        retained = 0
        for name,size,digest in samples():
            if matches(root/name,size,digest):
                targets.append((name,size,digest))
            elif os.path.lexists(root/name):
                retained += 1
        print(account['username'],'stock',len(targets),'different retained',retained,flush=True)
        if not apply or not targets:
            continue

        def clean(s, info):
            check(info['id']==uid and set(info['groups'])==roles,'Identity mismatch')
            token = s.get(nc+'/csrftoken',timeout=15,allow_redirects=False)
            check(token.status_code==200,'Missing CSRF token')
            s.headers['requesttoken'] = token.json()['token']
            for name,size,digest in targets:
                url = nc+'/remote.php/dav/files/'+uid+'/'+quote(name)
                obj = s.get(url,timeout=60,allow_redirects=False)
                tag = obj.headers.get('ETag','')
                check(obj.status_code==200 and tag.startswith('"') and tag.endswith('"')
                      and len(obj.content)==size and hashlib.sha256(obj.content).hexdigest()==digest
                      and matches(root/name,size,digest),'Stock file changed, stopped')
                result = s.delete(url,headers={'If-Match':tag},timeout=60,allow_redirects=False)
                check(result.status_code==204 and not os.path.lexists(root/name),
                      'Conditional removal HTTP '+str(result.status_code))
            print('Verified removed',len(targets),flush=True)
        check(pilot['login'](account,1,nc+'/apps/user_oidc/code',clean),'Login failed')


if __name__=='__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('--apply',action='store_true')
    main(args.parse_args().apply)
