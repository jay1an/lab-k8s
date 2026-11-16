#!/usr/bin/env python3
"""Build W4 using W2's actual public logout settings, keeping the original handoff lifecycle."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import time
from urllib.parse import urlsplit
import uuid

ROOT=Path(__file__).resolve().parents[2]
NODE=Path('/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin/node')

def private(path):
    path=Path(path).resolve()
    if stat.S_IMODE(path.stat().st_mode)!=0o600 or stat.S_IMODE(path.parent.stat().st_mode)!=0o700:
        raise RuntimeError('Expected private handoff/config permissions')
    return json.loads(path.read_text())

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--handoff',required=True,type=Path)
    ap.add_argument('--logout',required=True,type=Path)
    ap.add_argument('--build-only',action='store_true',help='Build separate review assets without binding or stopping the live preview')
    args=ap.parse_args()
    os.umask(0o077)
    h=private(args.handoff);logout=private(args.logout)
    if h.get('synthetic') is not True or h.get('state')!='backends_ready' or h.get('candidate_id')!=logout.get('candidate_id'):
        raise RuntimeError('Candidate identity/state mismatch')
    deadline=datetime.datetime.fromisoformat(h['expires_at'].replace('Z','+00:00'))
    if deadline<=datetime.datetime.now(datetime.timezone.utc):raise RuntimeError('Candidate has expired')
    public=urlsplit(h['public_origin']);issuer=urlsplit(h['idp_issuer'])
    for raw in (h['public_origin'],h['idp_issuer']):
        u=urlsplit(raw)
        if u.scheme!='http' or u.hostname!='127.0.0.1' or '@' in u.netloc or not u.port or u.query or u.fragment:
            raise RuntimeError('Only exact private loopback origins are supported by this reviewer')
    if logout['issuer']!=h['idp_issuer'] or logout['end_session_endpoint']!=h['idp_issuer']+'/protocol/openid-connect/logout':
        raise RuntimeError('Logout issuer/endpoint mismatch')
    if logout['post_logout_redirect_uri']!=h['public_origin']+'/lab/signed-out':raise RuntimeError('Logout redirect mismatch')
    if logout['client_id']!='coder':raise RuntimeError('Unexpected candidate client')
    if not args.build_only:
        with socket.socket() as s:
            if s.connect_ex((public.hostname,public.port))==0:raise RuntimeError('Public port is already occupied; no process was stopped')
    out=ROOT/'target/review-round8f'/('identity-'+uuid.uuid4().hex[:8]);out.mkdir(parents=True,mode=0o700)
    env=dict(os.environ,PATH=str(NODE.parent)+':'+os.environ.get('PATH',''),
             VITE_PORTAL_ENV='identity',VITE_ALLOW_FIXTURE='false',VITE_IDP_STATIC_CONFIG='true',
             VITE_IDP_ISSUER=logout['issuer'],VITE_IDP_TRUSTED_ISSUER=logout['issuer'],
             VITE_IDP_CLIENT_ID=logout['client_id'],VITE_IDP_END_SESSION_ENDPOINT=logout['end_session_endpoint'],
             VITE_IDP_POST_LOGOUT_REDIRECT=logout['post_logout_redirect_uri'])
    with (out/'build.log').open('wb') as log:
        built=subprocess.run([str(NODE),'node_modules/vite/bin/vite.js','build','--outDir',str(out/'dist')],
                             cwd=ROOT/'web/lab-portal',env=env,stdout=log,stderr=subprocess.STDOUT,timeout=120)
    if built.returncode:raise RuntimeError('Front-end build failed; private log preserved')
    if args.build_only:
        info={'candidate_id':h['candidate_id'],'backend_ref':h['source_ref'],
              'integration_ref':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
              'public_origin':h['public_origin'],'expires_at':h['expires_at'],'run':str(out),
              'dist':str(out/'dist'),'build_only':True,'live_preview_modified':False,
              'logout_config_sha256':hashlib.sha256(args.logout.read_bytes()).hexdigest()}
        (out/'build-only.json').write_text(json.dumps(info,indent=2))
        print(json.dumps(info))
        return
    preview=ROOT/'web/lab-portal/integration/identity-preview.mjs'
    with (out/'preview.log').open('wb') as log:
        child=subprocess.Popen([str(NODE),str(preview),'--handoff',str(args.handoff.resolve()),'--dist',str(out/'dist')],
                               cwd=ROOT/'web/lab-portal',env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
    try:
        for _ in range(50):
            if child.poll() is not None:raise RuntimeError('Preview exited; no backend was changed')
            with socket.socket() as s:
                if s.connect_ex((public.hostname,public.port))==0:break
            time.sleep(.1)
        else:raise RuntimeError('Preview startup timed out')
        start_ticks=Path(f'/proc/{child.pid}/stat').read_text().split(') ',1)[1].split()[19]
        info={'candidate_id':h['candidate_id'],'backend_ref':h['source_ref'],
              'integration_ref':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
              'public_origin':h['public_origin'],'expires_at':h['expires_at'],'preview_pid':child.pid,'preview_start_ticks':start_ticks,
              'original_handoff':str(args.handoff.resolve()),'actual_logout_config':str(args.logout.resolve()),
              'handoff_copied_or_modified':False,'public_static_build_config':True,'run':str(out),
              'logout_config_sha256':hashlib.sha256(args.logout.read_bytes()).hexdigest()}
        (out/'integration.json').write_text(json.dumps(info,indent=2))
        print(json.dumps(info))
    except BaseException:
        child.terminate()
        try:child.wait(timeout=5)
        except subprocess.TimeoutExpired:child.kill();child.wait()
        raise

if __name__=='__main__':main()
