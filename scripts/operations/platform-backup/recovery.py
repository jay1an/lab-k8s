"""Escrow the two decryption keys with an operator passphrase, independent of node disks."""
import getpass
import hashlib
import os
from pathlib import Path
import runpy
import secrets
import sys

b=runpy.run_path(str(Path(__file__).with_name('backup.py')))
require=b['require']


def derive(password,salt):
    return hashlib.scrypt(password.encode(),salt=salt,n=2**17,r=8,p=1,maxmem=256*1024*1024,dklen=32)


def seal(password, keys):
    salt=secrets.token_bytes(16)
    return salt+b['encrypt'](derive(password,salt),'lab-platform-keys-v1',keys)


def unseal(password,blob):
    cipher=b['AESGCM'](derive(password,blob[:16]))
    raw=cipher.decrypt(blob[16:28],blob[28:],b'lab-platform-keys-v1')
    require(len(raw)==64,'Invalid key package')
    return raw


def escrow():
    pg=b['run'](['/usr/bin/head','-c','33',b['PG_HOME']/'key'],user=1000,group=1000,extra_groups=[])
    et=b['read'](b['ETCD_HOME']/'key',32)
    require(len(pg)==len(et)==32,'key unavailable')
    keys=pg+et
    path=b['BASE']/('lab-keyset-'+hashlib.sha256(keys).hexdigest()[:16]+'.enc')
    for kind,key in [('pg',pg),('etcd',et)]:
        folder=b['BASE']/('lab-'+kind+'-v1')
        b['decrypt'](key,max(folder.glob('*.aes')))
    if not path.exists():
        require(sys.stdin.isatty(),'Interactive terminal required for recovery passphrase')
        password=getpass.getpass('新建独立备份恢复口令（至少 16 个字符，请保存到密码管理器） ')
        require(len(password)>=16,'Recovery passphrase too short')
        require(password==getpass.getpass('再次输入恢复口令 '),'Passphrases do not match')
        b['atomic'](path,seal(password,keys))
    else:
        password=getpass.getpass('输入已有备份恢复口令进行校验 ')
    require(unseal(password,b['read'](path,256))==keys,'key recovery failed')
    print('PASS encrypted recovery keyset readback',path.name)


if __name__=='__main__':
    # For recovery on a trusted replacement host. Never replaces existing keys.
    if len(sys.argv)!=3:
        raise SystemExit('usage: recovery.py KEYSET.enc NEW_PRIVATE_DIRECTORY')
    os.umask(0o077)
    path=Path(sys.argv[1])
    folder=Path(sys.argv[2])
    try:
        raw=unseal(getpass.getpass('备份恢复口令 '),b['read'](path,256))
        require(path.name=='lab-keyset-'+hashlib.sha256(raw).hexdigest()[:16]+'.enc','wrong keyset')
        folder.mkdir(mode=0o700)
        b['atomic'](folder/'pg.key',raw[:32])
        b['atomic'](folder/'etcd.key',raw[32:])
        print('PASS recovered keys to new private directory')
    except Exception as exc:
        raise SystemExit('Key recovery stopped: '+type(exc).__name__) from None
