"""R44 only. Prepare private DAV without enabling a Nextcloud mount or changing workspaces."""
import base64
import datetime as dt
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit

import yaml
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

sys.path.insert(0,str(Path(__file__).resolve().parent))
from exchange_ready import directory, prepare, state, ns, sid, publisher, b, require, get, k
from exchange_volume import volume, phase, runtime
from exchange_init import health
from exchange_pilot import binding

name='exchange-dav-'+sid
dns=name+'.'+ns+'.svc'
tls=directory/'dav-tls'


def issue():
    if not tls.exists():
        tls.mkdir(mode=0o700)
        now=dt.datetime.now(dt.timezone.utc)
        def build(cn,key,issuer):
            subject=x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,cn)])
            return (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer or subject)
                    .public_key(key.public_key()).serial_number(x509.random_serial_number())
                    .not_valid_before(now-dt.timedelta(minutes=5)).not_valid_after(now+dt.timedelta(days=90)))
        signer=ec.generate_private_key(ec.SECP256R1())
        key=ec.generate_private_key(ec.SECP256R1())
        san=x509.DNSName(dns)
        ca=(build('R50 '+sid,signer,None).add_extension(x509.BasicConstraints(True,0),True)
            .add_extension(x509.NameConstraints([san],None),True).sign(signer,hashes.SHA256()))
        cert=(build(name,key,ca.subject).add_extension(x509.BasicConstraints(False,None),True)
              .add_extension(x509.SubjectAlternativeName([san]),False)
              .add_extension(x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.SERVER_AUTH]),False)
              .sign(signer,hashes.SHA256()))
        pem=serialization.Encoding.PEM
        (tls/'ca.pem').write_bytes(ca.public_bytes(pem))
        (tls/'tls.crt').write_bytes(cert.public_bytes(pem))
        (tls/'tls.key').write_bytes(key.private_bytes(pem,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    subprocess.run(['openssl','verify','-CAfile',tls/'ca.pem','-verify_hostname',dns,tls/'tls.crt'],check=True)


def provision(obj):
    meta=obj['metadata']
    args=[obj['kind'],meta['name'],'-n',meta['namespace']]
    if not k('get',*args,'--ignore-not-found','-o','name'):
        print(k('create','-f','-',obj=obj))
    live=get(*args)
    for key in obj.keys()-{'metadata'}:
        if key=='spec':
            for field,val in obj[key].items():
                require(live[key].get(field, [] if val==[] else None)==val,'drift '+args[0]+' '+field)
        else:
            require(obj[key]==live.get(key),'drift '+args[0]+' '+key)


def publish(dep):
    issue()
    for suffix in ('dav','cloud'):
        obj=yaml.safe_load((state/'manifests'/('networkpolicy-'+suffix+'.yaml')).read_text())
        require(obj['metadata']['namespace']==(ns if suffix=='dav' else 'lab-cloud'),'network namespace')
        provision(obj)
    for part,files in [('auth',[state/'auth.json']),('tls',[tls/'tls.crt',tls/'tls.key'])]:
        meta=dict(name='exchange-dav-'+part+'-'+sid,namespace=ns)
        obj=dict(apiVersion='v1',kind='Secret',metadata=meta,type='Opaque',immutable=part=='tls',
                 data={f.name:base64.b64encode(f.read_bytes()).decode() for f in files})
        provision(obj)
    provision(yaml.safe_load((state/'manifests/service.yaml').read_text()))
    if not k('get','deployment',name,'-n',ns,'--ignore-not-found','-o','name'):
        with publisher(dav=True) as actor:
            require(phase()=='ready' and volume()[1]==json.loads((directory/'volume.json').read_text())['volume_handle'],
                    'binding changed')
            print(k(*actor,'create','-f','-',obj=dep))


def probe():
    print(k('-n',ns,'rollout','status','deployment/'+name,'--timeout=105s'))
    pod,=get('pods','-n',ns,'-l','app=lab-exchange-dav,lab.example/storage-id='+sid)['items']
    spec=pod['spec']
    require(spec['containers'][0]['image']==runtime['DAV_IMAGE'] and
            spec['volumes'][0]['persistentVolumeClaim']['claimName']=='exchange-'+sid,'DAV pod drift')
    status=health(volume()[1])
    replicas=status['volume']['replicas'] if status else []
    desired=get('volumes.longhorn.io',volume()[1],'-n','longhorn-system')['spec']['numberOfReplicas']
    require(desired in (1,2) and len(replicas)==desired and all(r['healthy'] for r in replicas)
            and len({r['node'] for r in replicas})==desired and
            {r['node'] for r in replicas}<={'lab-t4-01','lab-t4-02'},'replica state')
    print('PASS healthy replicas',desired,'and share manager')
    url=json.loads((state/'plan.json').read_text())['nextcloud']['url']
    creds=json.loads((state/'nextcloud-credential.json').read_text())
    require(urlsplit(url).hostname==dns and creds['username']==b['nc_uid'],'DAV target')
    code="""
    [$ca,$url,$user,$pass]=json_decode(stream_get_contents(STDIN),true);
    function probe($path,$auth){
        global $ca;
        $c=curl_init($path);
        curl_setopt_array($c,[CURLOPT_PROXY=>'',CURLOPT_CONNECTTIMEOUT=>5,CURLOPT_TIMEOUT=>12,
            CURLOPT_CAINFO_BLOB=>$ca,CURLOPT_RETURNTRANSFER=>true,CURLOPT_HTTPHEADER=>['Depth: 0'],
            CURLOPT_SSL_VERIFYPEER=>true,CURLOPT_SSL_VERIFYHOST=>2,CURLOPT_CUSTOMREQUEST=>'PROPFIND']);
        if($auth!==null)curl_setopt($c,CURLOPT_USERPWD,$auth);
        curl_exec($c);
        return [curl_errno($c),curl_getinfo($c,CURLINFO_HTTP_CODE)];
    }
    $auth=$user.':'.$pass;
    echo json_encode([probe($url,$auth),probe($url,null),probe($url,$user.':wrong'),
        probe(str_replace('/'.$user.'/','/other/',$url),$auth)]);
    """
    result=json.loads(k('-n','lab-cloud','exec','-i','cloud-0','-c','app','--','php','-r',code,
                        obj=[(tls/'ca.pem').read_text(),url,creds['username'],creds['password']]))
    print('Cloud TLS PROPFIND valid, anonymous, invalid, foreign',result)
    require(result[:3]==[[0,207],[0,401],[0,401]] and result[3] in ([0,401],[0,403],[0,404]),'DAV check failed')
    require(phase()=='ready' and not k('get','rolebinding','lab-exchange-dav-publisher','-n',ns,
            '--ignore-not-found','-o','name'),'postcondition')
    print('PASS private DAV backend. Cloud grants unchanged.')


if __name__=='__main__':
    require(sys.argv[1:] in ([],['--apply']),'usage: exchange_dav_live.py [--apply]')
    binding()
    dep=prepare()
    if len(sys.argv)==2:
        publish(dep)
    probe()
