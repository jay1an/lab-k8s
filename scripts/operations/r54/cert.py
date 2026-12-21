"""Private index CA is never mounted into the service or any workspace."""
import subprocess as sp, tempfile,base64
from pathlib import Path
def issue(k,ns,host):
    secret=ns+'-server'
    def exists(name):return k('-n',ns,'get','secret',name,'--ignore-not-found','-o','name')
    def read(name,field):return base64.b64decode(k('-n',ns,'get','secret',name,'-o','jsonpath={.data.tls\\.'+field+'}'))
    def save(name,key,crt):
        print(k('-n',ns,'create','secret','tls',name,'--cert='+str(crt),'--key='+str(key)))
    def ssl(*args):sp.run(['openssl',*args],check=True)
    ca=ns+'-issuer'
    with tempfile.TemporaryDirectory(dir='/dev/shm') as tmp:
        cak,cac,key,crt,req,ext=[Path(tmp)/v for v in ('ca.key','ca.crt','key','crt','req','ext')]
        new=['req','-new','-newkey','ec','-pkeyopt','ec_paramgen_curve:prime256v1','-nodes']
        if not exists(ca):
            ssl(*new,'-x509','-days','1825','-subj','/CN=Lab Python Index Issuer','-addext','basicConstraints=critical,CA:TRUE,pathlen:0','-addext','keyUsage=critical,keyCertSign,cRLSign','-addext','nameConstraints=critical,permitted;DNS:'+host,'-keyout',cak,'-out',cac)
            save(ca,cak,cac)
        cac.write_bytes(read(ca,'crt'))
        if not exists(secret):
            cak.write_bytes(read(ca,'key'))
            ssl(*new,'-subj','/CN='+host,'-keyout',key,'-out',req)
            ext.write_text('subjectAltName=DNS:'+host+'\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n')
            ssl('x509','-req','-in',req,'-CA',cac,'-CAkey',cak,'-CAcreateserial','-days','365','-extfile',ext,'-out',crt)
            save(secret,key,crt)
        crt.write_bytes(read(secret,'crt'))
        ssl('verify','-CAfile',cac,'-verify_hostname',host,crt)
        ssl('x509','-in',crt,'-noout','-checkend','2592000')
        return secret,cac.read_bytes()
