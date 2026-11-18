#!/usr/bin/env python3
"""Inspect, or explicitly retry, the reviewed failed Home via normal OIDC/CSRF.

Credentials/cookies remain in memory. Every form/redirect/request is restricted
to the existing two HTTPS candidate origins. TLS and OIDC state checks stay on.
"""
import argparse
import http.cookiejar
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import ssl
import urllib.error
import urllib.parse
import urllib.request
import uuid

BASE='https://coder-candidate.lab.internal'
IDP='https://idp-candidate.lab.internal'


def checked(url):
    u=urllib.parse.urlsplit(url)
    if u.scheme!='https' or u.hostname not in ('coder-candidate.lab.internal','idp-candidate.lab.internal') or (u.port or 443)!=443 or '@' in u.netloc:
        raise ValueError('authentication destination outside the candidate origins')
    return url


class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        checked(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)


class LoginForm(HTMLParser):
    def __init__(self):
        super().__init__();self.active=False;self.action=None;self.fields={}

    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='form' and a.get('id')=='kc-form-login':
            self.active=True;self.action=a.get('action')
        if self.active and tag=='input' and a.get('name') and a.get('type') in ('hidden','submit'):
            self.fields[a['name']]=a.get('value','')

    def handle_endtag(self,tag):
        if tag=='form':self.active=False


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle',required=True,type=Path)
    parser.add_argument('--retry',action='store_true')
    args=parser.parse_args();os.umask(0o077)
    bundle=args.bundle.resolve();root=bundle.parents[1]
    plan=json.loads((bundle/'PLAN.json').read_text())
    accounts=json.loads((root/'target/prepare-a1-68d115ec/private/browser-accounts.json').read_text())['accounts']
    account=next(a for a in accounts if a['lab_admin'])
    context=ssl.create_default_context(cafile=str(root/'docs/coordination/executed/A1/candidate-ca.crt'))
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=context),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),Redirect())

    def request(url,body=None,headers=None):
        checked(url)
        req=urllib.request.Request(url,data=body,headers=headers or {})
        try:
            with opener.open(req,timeout=15) as response:
                return response.status,response.geturl(),response.read()
        except urllib.error.HTTPError as error:
            raise RuntimeError('candidate request returned HTTP '+str(error.code)) from None

    _,url,body=request(BASE+'/api/v2/users/oidc/callback?redirect=%2Flab%2F')
    if urllib.parse.urlsplit(url).hostname!='idp-candidate.lab.internal':
        raise ValueError('expected the official IdP login page')
    form=LoginForm();form.feed(body.decode())
    if not form.action:raise ValueError('expected Keycloak login form')
    action=checked(urllib.parse.urljoin(url,form.action))
    if urllib.parse.urlsplit(action).hostname!='idp-candidate.lab.internal':
        raise ValueError('credentials must go to the IdP')
    fields={**form.fields,'username':account['username'],'password':account['password']}
    request(action,urllib.parse.urlencode(fields).encode(),{'Content-Type':'application/x-www-form-urlencoded'})
    _,_,body=request(BASE+'/api/v2/lab/platform/me')
    me=json.loads(body);owner=plan['pending_home_owner'];home=me['home']
    if me['subject']['coder_user_id']!=owner or not me['subject']['is_admin']:
        raise ValueError('unexpected administrator identity')
    error=home.get('last_error') or {}
    result={'owner':owner,'state':home['status'],'task_id':home.get('provision_task_id'),'retried':False,
            'error_code':error.get('code'),'error_message':error.get('message')}
    if args.retry and home['status']=='FAILED':
        if not plan.get('retry_failed_task_id') or home.get('provision_task_id')!=plan['retry_failed_task_id']:
            raise ValueError('failed task differs from the reviewed request')
        status,_,body=request(BASE+'/api/v2/lab/platform/admin/users/'+owner+'/home',b'{}',
                             {'Content-Type':'application/json','Origin':BASE,'X-Lab-CSRF':me['csrf_token'],
                              'Idempotency-Key':str(uuid.uuid4())})
        if status!=202:raise RuntimeError('unexpected Home retry response')
        new=json.loads(body)
        result.update(retried=True,new_state=new['status'],new_task_id=new.get('provision_task_id'))
    file=bundle/'evidence'/('home-retried.json' if result['retried'] else 'home-retry-inspect.json')
    file.write_text(json.dumps(result,indent=2));file.chmod(0o600)
    print(json.dumps(result))


if __name__=='__main__':
    try:main()
    except Exception as error:
        # Exception URLs may contain OIDC codes; never print the URL or cookies.
        if isinstance(error,(ValueError,RuntimeError)):print('Home retry stopped: '+str(error))
        else:print('Home retry stopped: '+type(error).__name__)
        raise SystemExit(1) from None
