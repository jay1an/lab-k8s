#!/usr/bin/env python3
"""Validate current Runtime projections against the real API without saving them.

The Go reviewer forces dryRun=All on Kubernetes writes and sends Policy reports
only to a local fixture. kubectl impersonates the deployed Runtime account.
"""
import argparse
import base64
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
ENV = {k:v for k,v in os.environ.items() if k.lower() not in ('http_proxy','https_proxy','all_proxy')}


def kube(*args):
    return json.loads(subprocess.check_output(['kubectl',*args,'-o','json'],env=ENV))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError('unexpected internal redirect')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--outdir',type=Path,required=True)
    args=p.parse_args();os.umask(0o077)
    out=args.outdir.resolve();out.mkdir(mode=0o700,parents=True,exist_ok=True)
    binary=out/'lab-runtime-review'
    env=dict(ENV,GOPROXY='off',CGO_ENABLED='0')
    subprocess.run([str(ROOT.parent/'tools/go/bin/go'),'build','-o',str(binary),'./cmd/lab-runtime-review'],
                   cwd=ROOT/'services/lab-runtime',env=env,check=True,capture_output=True)
    token=base64.b64decode(kube('-n','lab-policy','get','secret','lab-policy-tokens')['data']['runtime']).decode()
    ip=kube('-n','lab-policy','get','service','lab-policy-internal')['spec']['clusterIP']
    request=urllib.request.Request('http://'+ip+':8100/internal/v1/runtime/desired-state',
                                   headers={'Authorization':'Bearer '+token})
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open(request,timeout=5) as response:data=response.read()
    snapshot=out/'snapshot.json';snapshot.write_bytes(data);snapshot.chmod(0o600)
    proxy=subprocess.Popen(['kubectl','--as=system:serviceaccount:lab-runtime-system:lab-runtime',
                            'proxy','--port=0','--address=127.0.0.1'],env=ENV,
                           stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(proxy.stdout,selectors.EVENT_READ)
            if not selector.select(10):raise RuntimeError('local review proxy failed to start')
        endpoint='http://'+proxy.stdout.readline().strip().split()[-1]
        result=subprocess.run([str(binary),'--proxy',endpoint,'--snapshot',str(snapshot),
                               '--out',str(out/'result.json')],env=ENV,capture_output=True,text=True,timeout=40)
        (out/'review.log').write_text(result.stdout+result.stderr)
        report=json.loads((out/'result.json').read_text())
        report['source_ref']=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip()
        (out/'result.json').write_text(json.dumps(report,indent=2))
        print(json.dumps({'passed':report['passed'],'requests':len(report['requests']),
                          'all_writes_dry_run':report['all_writes_dry_run'],
                          'local_fixture_ready_reports':report['local_fixture_ready_reports']}))
        return result.returncode
    finally:
        proxy.terminate()
        try:proxy.wait(timeout=5)
        except subprocess.TimeoutExpired:proxy.kill();proxy.wait()


if __name__=='__main__':
    sys.exit(main())
