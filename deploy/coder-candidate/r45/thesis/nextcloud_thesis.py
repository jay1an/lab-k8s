#!/usr/bin/env python3
"""Teacher-confirmed archive of one Nextcloud groupfolder into a separate receive dir.
Reads via real WebDAV using the teacher's own Nextcloud credentials; never writes
the groupfolder or final archive. No credentials are logged.
"""
import argparse, hashlib, json, os, shutil, sys, tempfile
from pathlib import Path
from urllib.parse import quote, unquote, urlparse
import xml.etree.ElementTree as ET
import requests

RESERVED = {"MANIFEST.json"}

def trusted_teacher_groups():
    groups = {g.strip() for g in os.environ.get("LAB_THESIS_TEACHER_GIDS", "").split(",") if g.strip()}
    pid = os.environ.get("LAB_THESIS_OIDC_PROVIDER_ID", "").strip()
    if pid:
        if not pid.isdigit(): raise SystemExit(json.dumps({"stage":"config","error":"provider id must be numeric"}))
        groups.add(hashlib.sha256((pid + "_0_/lab-teachers").encode()).hexdigest())
    if os.environ.get("LAB_THESIS_ISOLATED") == "1":
        groups.add("lab-teachers")
    return groups

def current_groups(base, user, password):
    r = requests.get(base.rstrip('/') + '/ocs/v2.php/cloud/user?format=json',
                     auth=(user, password), headers={'OCS-APIRequest':'true'}, timeout=20)
    r.raise_for_status()
    d = r.json()['ocs']['data']
    if d.get('id') != user: raise SystemExit(json.dumps({'stage':'identity','error':'authenticated user mismatch'}))
    return set(d.get('groups') or [])

def dav_files(base, user, password, folder):
    url = base.rstrip('/') + '/remote.php/dav/files/' + quote(user, safe='') + '/' + quote(folder, safe='') + '/'
    r = requests.request('PROPFIND', url, auth=(user, password), headers={'Depth':'1'}, timeout=20)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    names=[]
    for href in root.iter():
        if not href.tag.endswith('href'): continue
        p = urlparse(href.text).path.rstrip('/')
        if p.endswith('/'+folder) or p.endswith('/'+folder+'/'): continue
        name = unquote(p.rsplit('/',1)[-1])
        if name: names.append(name)
    return sorted(set(names))

def archive(base, user, password, owner, receive_root):
    folder='thesis-'+owner
    names=dav_files(base,user,password,folder)
    if not names: raise SystemExit(json.dumps({'stage':'read','error':'no submission'}))
    if RESERVED.intersection(names):
        return {"status":"reserved","error":"reserved filename MANIFEST.json; rename before submission"}
    parent=Path(receive_root); parent.mkdir(parents=True, exist_ok=True)
    dest=parent/owner
    snap=[]
    for n in names:
        r=requests.get(base.rstrip('/')+'/remote.php/dav/files/'+quote(user,safe='')+'/'+quote(folder,safe='')+'/'+quote(n,safe=''), auth=(user,password), timeout=20)
        r.raise_for_status(); snap.append((n,r.content))
    manifest={'owner_id':owner,'files':[{'name':n,'sha256':hashlib.sha256(b).hexdigest()} for n,b in snap],
              'archived_by':user,'state':'QUEUED_FOR_WATCHER','immutable_submission':False}
    payload=json.dumps(manifest,sort_keys=True,separators=(',',':')).encode()
    if dest.exists():
        old=json.loads((dest/'MANIFEST.json').read_bytes())
        same_state=old.get('state')==manifest['state'] and old.get('files')==manifest['files']
        same=all((dest/n).is_file() and (dest/n).read_bytes()==b for n,b in snap) and same_state
        return {'status':'duplicate'} if same else {'status':'conflict','error':'first batch preserved'}
    tmp=Path(tempfile.mkdtemp(prefix='.incoming-'+owner+'-',dir=parent))
    try:
        for n,b in snap: (tmp/n).write_bytes(b)
        (tmp/'MANIFEST.json').write_bytes(payload)
        os.rename(tmp,dest)
        return {'status':'queued_for_watcher','batch':'first'}
    except OSError:
        shutil.rmtree(tmp,ignore_errors=True); raise

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--base',required=True); p.add_argument('--teacher',required=True); p.add_argument('--password-file',required=True); p.add_argument('--owner',required=True); p.add_argument('--receive-root',required=True)
    a=p.parse_args(); pw=Path(a.password_file).read_text().strip()
    groups=current_groups(a.base,a.teacher,pw)
    if not trusted_teacher_groups().intersection(groups):
        print(json.dumps({'stage':'permission','error':'trusted teacher group required'})); raise SystemExit(1)
    print(json.dumps(archive(a.base,a.teacher,pw,a.owner,a.receive_root)))
