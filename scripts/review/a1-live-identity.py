#!/usr/bin/env python3
"""Exercise approved A1 accounts through real canonical HTTPS, not a browser.

Never logs OIDC state/code, cookies, tokens, passwords or raw auth HTML. Uses
separate standard CookieJars and verifies TLS against the new candidate CA.
Only writes one access request then cancels it; never grants or starts compute.
"""
import argparse
import html
from html.parser import HTMLParser
from http.cookiejar import CookieJar
import json
import re
import ssl
from pathlib import Path
import urllib.error
import urllib.parse
import urllib.request
import uuid

CODER = "https://coder-candidate.lab.internal"
IDP = "https://idp-candidate.lab.internal"
API = CODER + "/api/v2/lab/platform"
REALM = "/realms/lab-candidate"


def allowed(url):
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" or "@" in u.netloc or u.port not in (None, 443) or u.hostname not in ("coder-candidate.lab.internal", "idp-candidate.lab.internal"):
        raise ValueError("request target outside registered candidate origins")


class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        allowed(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Forms(HTMLParser):
    def __init__(self):
        super().__init__(); self.forms = []; self.current = None
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.current = {"attrs": a, "fields": {}}; self.forms.append(self.current)
        elif tag in ("input", "button") and self.current is not None and a.get("name"):
            self.current["fields"][a["name"]] = a.get("value", "")
    def handle_endtag(self, tag):
        if tag == "form":
            self.current = None


class Session:
    def __init__(self, ca):
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Redirect(), urllib.request.HTTPCookieProcessor(self.jar), urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(ca))))
    def request(self, method, url, body=None, headers=None, form=False):
        allowed(url)
        if body is not None:
            body = urllib.parse.urlencode(body).encode() if form else json.dumps(body).encode()
        h = {"Content-Type": "application/x-www-form-urlencoded" if form else "application/json", **(headers or {})}
        req = urllib.request.Request(url, data=body, method=method, headers=h)
        try:
            with self.opener.open(req, timeout=25) as r:
                return r.status, r.read(), r.url
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.url
    def json(self, method, url, body=None, headers=None, status=200):
        st, raw, _ = self.request(method, url, body, headers)
        if st != status:
            raise RuntimeError("unexpected HTTP " + str(st) + " at " + urllib.parse.urlsplit(url).path)
        return json.loads(raw) if raw else {}
    def submit(self, page_url, text, fields, form_id=None):
        p = Forms(); p.feed(text)
        f = next((f for f in p.forms if f['attrs'].get('id') == form_id), None) if form_id else (p.forms[0] if p.forms else None)
        if f is None:
            raise RuntimeError("expected identity form not found")
        action = urllib.parse.urljoin(page_url, f['attrs'].get('action', page_url))
        allowed(action)
        parsed = urllib.parse.urlsplit(action)
        if parsed.hostname != 'idp-candidate.lab.internal' or not parsed.path.startswith(REALM + '/'):
            raise RuntimeError("refuse credentials outside candidate realm")
        return self.request('POST', action, {**f['fields'], **fields}, {'Origin': IDP}, form=True)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--bundle', required=True, type=Path); a = ap.parse_args(); b = a.bundle.resolve()
    credentials = json.loads((b/'private/a1-inputs.json').read_text())
    identities = {u['alias']:u for u in json.loads((b/'evidence/identity-created.json').read_text())['users']}
    cfg = json.loads(Session(b/'candidate-ca.crt').request('GET',CODER+'/lab/identity-config.json')[1])
    assert cfg['issuer'] == IDP+REALM and cfg['post_logout_redirect_uri'] == CODER+'/lab/signed-out'
    rows=[]
    completed=False
    def record(name, condition, **evidence):
        if not condition:raise AssertionError(name)
        rows.append({'name':name,'passed':True,**evidence})
    sessions={}
    request_id=None
    try:
        for alias in ('member','admin'):
            s=Session(b/'candidate-ca.crt');sessions[alias]=s
            st, page, url=s.request('GET',CODER+'/api/v2/users/oidc/callback?redirect=%2Flab%2F')
            parsed=urllib.parse.urlsplit(url)
            assert st==200 and parsed.hostname=='idp-candidate.lab.internal' and parsed.path==REALM+'/protocol/openid-connect/auth'
            text=page.decode();record(alias+' Chinese IdP form', 'lang="zh-CN"' in text and '密码' in text)
            st, raw, final=s.submit(url,text,{'username':'r8-'+alias,'password':credentials['passwords'][alias],'credentialId':''},'kc-form-login')
            assert st==200 and urllib.parse.urlsplit(final).hostname=='coder-candidate.lab.internal' and urllib.parse.urlsplit(final).path.startswith('/lab/')
            coder=s.json('GET',CODER+'/api/v2/users/me'); lab=s.json('GET',API+'/me')
            expected=identities[alias]['coder_user_id']
            record(alias+' real OIDC UUID and Lab role',coder['id']==lab['subject']['coder_user_id']==expected and lab['subject']['is_admin']==(alias=='admin'),coder_status=200,lab_status=200,is_admin=lab['subject']['is_admin'])
            record(alias+' own Home not configured',lab['home']['status']=='NOT_CONFIGURED')
        member=sessions['member'];admin=sessions['admin']
        st,_,_=member.request('GET',API+'/admin/users');record('member admin access refused',st==403,status=st)
        admin.json('GET',API+'/admin/users');record('admin user list readable',True)
        snapshot=member.json('GET',API+'/resources/snapshot')
        p=b/'evidence/real-resource-snapshot.json';p.write_text(json.dumps(snapshot,indent=2)+'\n');p.chmod(0o600)
        nodes=snapshot.get('nodes',[])
        names={n.get('name') or n.get('node_name') for n in nodes}
        record('real cluster nodes readable',names=={'lab-control-01','lab-t4-01','lab-t4-02'},nodes=sorted(names))
        workspaces=member.json('GET',API+'/workspaces');record('own workspace API empty',isinstance(workspaces.get('items'),list) and len(workspaces['items'])==0)
        csrf=member.json('GET',API+'/me')['csrf_token']
        body={'pool':'gpu-standard','spec':{'cpu_millicores':1000,'memory_bytes':1073741824,'gpu_standard':1,'gpu_premium':0,'scratch_bytes':0},'duration_seconds':3600,'reason':'A1 身份接线验收：随即取消，不创建工作区'}
        for token in (None,'incorrect'):
            headers={'Origin':CODER,'Idempotency-Key':str(uuid.uuid4())}
            if token:headers['X-Lab-CSRF']=token
            st,_,_=member.request('POST',API+'/requests',body,headers);record('Lab CSRF '+('missing' if token is None else 'incorrect')+' rejected',st==403,status=st)
        headers={'Origin':CODER,'X-Lab-CSRF':csrf,'Idempotency-Key':str(uuid.uuid4())}
        created=member.json('POST',API+'/requests',body,headers,status=201);request_id=created['id'];record('correct CSRF request recorded',created['status']=='PENDING',status=201)
        cancelled=member.json('POST',API+'/requests/'+request_id+'/cancel',{'reason':'验收完成，保持计算关闭'},headers);record('request cancelled without grant',cancelled['status']=='CANCELLED');request_id=None
        st,root,_=member.request('GET',CODER+'/');assert st==200
        match=re.search(r'<meta[^>]+property=["\']csrf-token["\'][^>]+content=["\']([^"\']+)',root.decode())
        if not match:raise RuntimeError('official Coder CSRF meta missing')
        member.json('POST',CODER+'/api/v2/users/logout',headers={'Origin':CODER,'X-CSRF-TOKEN':html.unescape(match[1])})
        logout=cfg['end_session_endpoint']+'?'+urllib.parse.urlencode({'client_id':cfg['client_id'],'post_logout_redirect_uri':cfg['post_logout_redirect_uri']})
        st,raw,url=member.request('GET',logout)
        if urllib.parse.urlsplit(url).hostname=='idp-candidate.lab.internal':
            # Keycloak 26.8's confirmation form has no id. Its submit button
            # carries confirmLogout; the exact candidate realm/action is still
            # checked before any form submission.
            forms=Forms();forms.feed(raw.decode())
            assert len(forms.forms)==1 and 'confirmLogout' in forms.forms[0]['fields']
            st,raw,url=member.submit(url,raw.decode(),{})
        record('IdP logout exact return',st==200 and url==CODER+'/lab/signed-out')
        for endpoint in (CODER+'/api/v2/users/me',API+'/me'):
            st,_,_=member.request('GET',endpoint);record('logged out '+urllib.parse.urlsplit(endpoint).path,st==401,status=st)
        record('independent admin unaffected',admin.json('GET',API+'/me')['subject']['coder_user_id']==identities['admin']['coder_user_id'])
        st,raw,url=member.request('GET',CODER+'/api/v2/users/oidc/callback?redirect=%2Flab%2F')
        record('new login needs IdP credentials',st==200 and urllib.parse.urlsplit(url).hostname=='idp-candidate.lab.internal' and 'name="password"' in raw.decode())
        completed=True
    finally:
        # A diagnostic exception must not leave a pending request. Never approve
        # or delete it to hide history; cancel through the normal caller API.
        if request_id and 'member' in sessions:
            s=sessions['member'];csrf=s.json('GET',API+'/me')['csrf_token']
            s.json('POST',API+'/requests/'+request_id+'/cancel',{'reason':'诊断中断，取消申请'},{'Origin':CODER,'X-Lab-CSRF':csrf,'Idempotency-Key':str(uuid.uuid4())})
        result={'passed':len(rows),'failed':0 if completed else 1,'completed':completed,'checks':rows,'real_browser':False,'transport':'real canonical HTTPS with standard CookieJar and explicit trusted CA','code_state_cookie_token_logged':False,'workspaces_created':False,'grants_created':False}
        p=b/'evidence/live-identity-protocol.json';p.write_text(json.dumps(result,indent=2)+'\n');p.chmod(0o600)
    print(json.dumps({k:v for k,v in result.items() if k!='checks'}))


if __name__=='__main__':main()
