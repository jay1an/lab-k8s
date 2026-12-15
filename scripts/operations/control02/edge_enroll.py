#!/usr/bin/python3 -IB
"""Interactive 02 registration. Never place a preauth key in arguments or logs."""
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def status():
    return json.loads(subprocess.check_output(['/usr/bin/tailscale','status','--json']))


def main():
    if os.geteuid()!=0 or os.uname().nodename!='lab-control-02' or not sys.stdin.isatty():
        raise SystemExit('Run interactively on 02')
    os.umask(0o077)
    before=status()
    if before['BackendState']=='NeedsLogin':
        key=getpass.getpass('请粘贴 VPS 签发的 tag:lab-router 一次性密钥（不回显） ').strip()
        if not 15<len(key)<1024 or any(c.isspace() for c in key):
            raise SystemExit('请只输入一次性密钥')
        with tempfile.NamedTemporaryFile(mode='w',dir='/run') as f:
            f.write(key)
            f.flush()
            p=subprocess.run(['/usr/bin/tailscale','up','--login-server=https://47.108.198.164',
                '--hostname=lab-control-02','--accept-dns=false','--accept-routes=false',
                '--advertise-routes=192.168.1.0/24','--timeout=45s','--auth-key=file:'+f.name],
                timeout=60,capture_output=True)
        if p.returncode:
            raise SystemExit('未完成注册，请检查 Headscale 密钥有效期和节点状态')
    after=status()
    node=after['Self']
    print('02',after['BackendState'],node['TailscaleIPs'],node.get('Tags'),node.get('PrimaryRoutes'))
    if after['BackendState']!='Running' or 'tag:lab-router' not in (node.get('Tags') or []):
        raise SystemExit('请核对标签，保留 01 路由')
    print('注册成功。请在 VPS 核对 sudo headscale nodes list-routes，暂时保留 01 的路由。')


if __name__=='__main__':
    main()
