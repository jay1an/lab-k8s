"""Optional live IdP and NAS checks for a private, restored Nextcloud web trial."""
import http.cookiejar
import select
import threading
import urllib.request
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit


@contextlib.contextmanager
def nas_subdir(name, writable=False):
    check(name in ('research-archive','datasets','models') and
          (not writable or name=='research-archive'), 'invalid mount scope')
    path = Path(tempfile.mkdtemp(dir='/run',prefix='nc-check-mount-'))
    source = '192.168.1.201:/nas/'+name
    mode = 'rw' if writable else 'ro'
    try:
        opts = mode+',nodev,nosuid,noexec,vers=4.2,proto=tcp,addr=192.168.1.201,hard,timeo=600,retrans=2'
        run(['mount','-i','-t','nfs4','-o',opts,source,str(path)],45)
        fields = run(['findmnt','-n','-M',str(path),'-o','SOURCE,OPTIONS']).decode().split()
        check(len(fields)==2 and fields[0]==source and mode in fields[1].split(','), 'NAS mount drift')
        yield path
    finally:
        if os.path.ismount(path):
            run(['umount',str(path)])
        path.rmdir()


def nas_probe():
    with nas_subdir('research-archive',True) as folder:
        # No writes under nextcloud-data, archive, inbox or any public library.
        code = """
import os,sys,secrets,tempfile
from pathlib import Path
root=Path(sys.argv[1])
for name in ('nextcloud-data','archive'):
    p=root/name
    if p.is_symlink() or not p.is_dir() or not os.access(p,os.R_OK|os.W_OK|os.X_OK):
        raise SystemExit(1)
with tempfile.NamedTemporaryFile(dir=root,prefix='.lab02-probe-') as f:
    body=secrets.token_bytes(128)
    f.write(body)
    f.flush()
    os.fsync(f.fileno())
    f.seek(0)
    if f.read()!=body: raise SystemExit(1)
if os.path.lexists(f.name): raise SystemExit(1)
"""
        run(['setpriv','--reuid=99','--regid=99','--clear-groups','/usr/bin/python3','-IB','-c',
             code,str(folder)])
    print('PASS UID 99 access and temporary NAS write/read/delete. Archive unmounted.',flush=True)


def tunnel(client, upstream):
    with client, upstream:
        upstream.settimeout(12)
        client.settimeout(12)
        try:
            upstream.connect(('192.168.1.205',443))
            while True:
                ready = select.select([client,upstream],[],[],15)[0]
                if not ready:
                    return
                for src in ready:
                    data = src.recv(65536)
                    if not data:
                        return
                    (upstream if src is client else client).sendall(data)
        except OSError:
            return


@contextlib.contextmanager
def idp_path(pool):
    # Only outbound sockets created before unshare can reach 01. No inbound host listener.
    run(['ip','address','add','192.168.1.205/32','dev','lo'])
    stop = threading.Event()
    workers = []
    with socket.socket() as listener:
        listener.bind(('192.168.1.205',443))
        listener.listen(8)
        listener.settimeout(0.3)
        def serve():
            while pool and not stop.is_set():
                try:
                    client,_ = listener.accept()
                except socket.timeout:
                    continue
                worker = threading.Thread(target=tunnel,args=(client,pool.pop()),daemon=True)
                workers.append(worker)
                worker.start()
        task = threading.Thread(target=serve,daemon=True)
        task.start()
        try:
            yield
        finally:
            stop.set()
            task.join(1)


def browser_callback(url):
    print('LAB_AUTH '+url,flush=True)
    return json.loads(sys.stdin.buffer.readline(32768))


def signed_checks(authorize=browser_callback, connect=None, after=None):
    cookies = http.cookiejar.CookieJar()
    def fetch(path, method='GET', headers=None, body=None):
        req = urllib.request.Request('https://'+host+path)
        cookies.add_cookie_header(req)
        conn = connect() if connect else http.client.HTTPConnection('127.0.0.1',8080,timeout=25)
        try:
            conn.request(method,path,body=body,headers={'Host':host,**dict(req.header_items()),**(headers or {})})
            response = conn.getresponse()
            cookies.extract_cookies(response,req)
            print(method,path.partition('?')[0].split('/remote.php/')[0] or 'DAV',response.status,flush=True)
            return response.status,response.getheader('Location',''),response.read(2*1024*1024)
        finally:
            conn.close()
    status,url,_ = fetch('/apps/user_oidc/login/1')
    check(status in (302,303) and url.startswith('https://idp.lab.apple1ab.site/realms/lab-candidate/'),
          'OIDC discovery or redirect failed')
    reply = authorize(url)
    cb = urlsplit(reply['callback'])
    uid = reply['uid']
    check(cb.scheme=='https' and cb.netloc==host and cb.path=='/apps/user_oidc/code'
          and re.fullmatch('[a-f0-9]{64}',uid), 'invalid callback')
    check(fetch(cb.path+'?'+cb.query)[0]==303,'OIDC callback failed')
    status,_,body = fetch('/ocs/v2.php/cloud/user?format=json',headers={'OCS-APIRequest':'true'})
    check(status==200 and json.loads(body)['ocs']['data']['id']==uid, 'OIDC subject mismatch')
    status,_,body = fetch('/csrftoken')
    check(status==200,'session token unavailable')
    headers = {'requesttoken':json.loads(body)['token'],'Depth':'0','Content-Type':'application/xml',
               'X-Requested-With':'XMLHttpRequest'}
    for lib in ('datasets','models'):
        status,_,body = fetch('/remote.php/dav/files/'+uid+'/'+lib,'PROPFIND',headers,
            b'<d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns"><d:prop><oc:permissions/></d:prop></d:propfind>')
        perms = ET.fromstring(body).findtext('.//{http://owncloud.org/ns}permissions') if status==207 else ''
        check(perms and 'G' in perms and not set('WCKDNV').intersection(perms), 'library permission mismatch')
        status,_,page = fetch('/apps/lab_library/'+lib)
        check(status==200 and b'data-allowed="1"' in page and b'id="lab-library-app"' in page,
              'direct upload page mismatch')
        print('PASS read-only DAV and upload page',lib,flush=True)
    print('PASS r22b Keycloak callback and subject',flush=True)
    if after is not None:
        after(fetch,headers['requesttoken'])
