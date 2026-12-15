"""01 side of the optional 02 login trial. Only the browser callback goes back to 02."""
import hashlib
import html
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import parse_qs, urlsplit

import requests

issuer = 'https://idp.lab.apple1ab.site/realms/lab-candidate'
callback = 'https://cloud.lab.apple1ab.site/apps/user_oidc/code'


def check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def validate(url):
    check(url.partition('?')[0] == issuer+'/protocol/openid-connect/auth', 'unexpected issuer')
    q = parse_qs(urlsplit(url).query)
    check(q.get('redirect_uri') == [callback] and q.get('client_id') == ['nextcloud']
          and q.get('code_challenge_method') == ['S256'] and q.get('code_challenge')
          and len(q.get('state', [])) == 1, 'unexpected client, callback or PKCE')
    return q['state']


def authorize(url):
    state = validate(url)
    path = Path(__file__).resolve().parents[3]/'target/prepare-home-r22f/private/accounts.json'
    account, = [x for x in json.loads(path.read_text())['accounts'] if x['username']=='r22b']
    with requests.Session() as client:
        client.trust_env = False
        form = client.get(url,timeout=15,allow_redirects=False)
        match = re.search(r'<form[^>]*action="([^"]+)"',form.text)
        check(form.status_code == 200 and match, 'Keycloak form missing')
        action = html.unescape(match[1])
        check(action.startswith(issuer+'/login-actions/'), 'unexpected form target')
        auth = client.post(action, data=dict(username='r22b',password=account['password'],
                                           credentialId=''),timeout=15,allow_redirects=False)
        redirect = auth.headers.get('Location','')
        query = parse_qs(urlsplit(redirect).query)
        check(auth.is_redirect and redirect.partition('?')[0] == callback
              and query.get('code') and query.get('state') == state, 'login rejected')
    return {'callback':redirect,'uid':hashlib.sha256(('1_0_'+account['idp_user_id']).encode()).hexdigest()}


def exchange(remote, producer):
    import shutil
    with subprocess.Popen(remote,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as dst:
        try:
            shutil.copyfileobj(producer.stdout,dst.stdin,1024*1024)
            check(producer.wait()==0, 'snapshot stream failed')
            dst.stdin.flush()
            sent = False
            for line in dst.stdout:
                if line.startswith(b'LAB_AUTH '):
                    check(not sent, 'duplicate login request')
                    answer = authorize(line[9:].strip().decode())
                    sent = True
                    dst.stdin.write(json.dumps(answer).encode()+b'\n')
                    dst.stdin.flush()
                else:
                    print(line.decode(errors='replace').rstrip(),flush=True)
            check(dst.wait() == 0 and sent, '02 acceptance incomplete')
        finally:
            dst.stdin.close()
