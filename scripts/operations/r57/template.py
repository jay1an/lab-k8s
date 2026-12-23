"""Render a private CPU candidate from the exact R54 tar and stage it via the official owner API."""
import hashlib
import gzip
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import time
import tempfile
import uuid

import requests

here=Path(__file__).resolve().parent
root=here.parents[2]
sys.path[:0]=[str(here),str(here.parent/'r54'),str(root/'deploy/workspace-images/personal-runtime')]
import online as src
import maintenance_host as pinned
from online import r,t,w,require
from render_r57 import patch_main

folder=root/'target/r57-live'
cpu=r.cpu
owner=src.owners[0]
template_id=r.old[cpu]['template_id']
initial='b1d32343-bdd2-4fa8-bf36-f45511e1f95b'
helper_sha='26e0e406834399f21f4edfa0b26f2c1c61c480d290140c0e912ed02882fcc110'
policy_sha='9de3c5eebad0e63e4d83bcb3c03f3bdf088d8d9cb70c144208f6c5adb4568ca0'
official={'cpu','memory','gpu_count','host','environment'}
expected=official | {'personal_image_id'}
assert initial==src.version(cpu) and w.a['username']=='r44qaabf396'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compiled(name):
    require(name in ('lab-policy','lab-policy-helper'),'binary name')
    path=folder/'bin'/name
    path.parent.mkdir(mode=0o700,exist_ok=True)
    if path.exists() and digest(path.read_bytes())==(helper_sha if name=='lab-policy-helper' else policy_sha):
        return path.read_bytes()
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        archive=subprocess.check_output(['git','archive','8a5a9273e736a2b6e133eac94c1ac50692ce5612',
            'services/lab-policy'],cwd=root)
        with tarfile.open(fileobj=io.BytesIO(archive)) as packed:
            packed.extractall(tmp,filter='data')
        subprocess.run([root.parent/'tools/go/bin/go','build','-trimpath','-buildvcs=false','-ldflags=-s -w',
                        '-o',path,'./cmd/'+name],cwd=Path(tmp)/'services/lab-policy',
                       env=dict(os.environ,GOPROXY='off',GOTOOLCHAIN='local',CGO_ENABLED='0'),check=True)
    data=path.read_bytes()
    require(digest(data)==(helper_sha if name=='lab-policy-helper' else policy_sha),name+' binary changed')
    return data


def render(original):
    tf=patch_main(original)
    old,=[line for line in tf.splitlines() if 'program = [contains(' in line and t.helper in line]
    # Bundle the fixed helper with the inactive version. Official builds still
    # use their original provisioner helper and their original policy checks.
    require(old.endswith(']'),'helper shape')
    pilot_guard='data.coder_workspace_owner.current.id == "'+owner+'"'
    new='  program = local.personal_image_expected ? tolist(["/bin/sh", abspath("${path.module}/scripts/lab-policy-helper-r57.sh")]) : tolist('+old.split('program = ')[1]+')'
    tf=tf.replace(old,new)
    tf=tf.replace('local.personal_image_helper_id == local.personal_image_id &&',
            pilot_guard+' &&\n    local.personal_image_helper_id == local.personal_image_id &&')
    tf=tf.replace('can(regex("@sha256:[0-9a-f]{64}$", local.personal_image_ref))',
                  'local.personal_image_ref == "'+pinned.REF+'"')
    tf=tf.replace('image_pull_policy = "IfNotPresent"','image_pull_policy = local.personal_image_expected ? "Never" : "IfNotPresent"',1)
    tf=tf.replace('display_name = "个人镜像 ID"', 'display_name = "个人镜像（可选）"')
    tf=tf.replace('由受信控制面传入的个人镜像 UUID；空值保持官方环境。镜像引用、摘要和 Jupyter 只从受信 helper 读取，不能由学生填写。','从门户选择个人镜像时自动填写。')
    for fragment in [new,pilot_guard, 'lab-policy-helper-r57',pinned.REF,'element(split("@sha256:", local.effective_image)',
                     'image             = local.effective_image','image_pull_policy = local.personal_image_expected',
                     'LAB_ENV_PERSONAL_IMAGE_ID','LAB_ENV_IMAGE_JUPYTER','local.personal_image_helper_id == local.personal_image_id',
                     'data "coder_parameter" "personal_image_id"', 'resource "terraform_data" "personal_image_gate"',
                     'python3 -IB /tmp/lab-student-env/student_env.py ensure','LAB_PYPI_URL=https://','exchange_expected   = var.enable_exchange']:
        require(tf.count(fragment)==1,'missing or duplicated template definition '+fragment[:38])
    result=subprocess.run([root.parent/'toolchain/bin/terraform','fmt','-no-color','-'],input=tf.encode(),capture_output=True)
    require(result.returncode==0,'Terraform formatting failed '+result.stderr.decode()[:250])
    return result.stdout


def build():
    data=src.build(cpu)
    require(digest(data)=='e0d74283143445e78d767e832e452f0d6979c7d5a8d3e57a332efca0865643a8','R54 CPU baseline')
    helper=gzip.compress(compiled('lab-policy-helper'),compresslevel=9,mtime=0)
    launcher=b"""#!/bin/sh
set -eu
umask 077
tool=$(mktemp -d /tmp/lab-policy-r57.XXXXXXXX)
trap 'rm -f -- "$tool/helper"; rmdir -- "$tool"' EXIT
trap 'exit 1' HUP INT TERM
gzip -dc "$(dirname "$0")/lab-policy-helper-r57.gz" > "$tool/helper"
printf '%s  %s\\n' 'EXPECTED' "$tool/helper" | sha256sum -c - >/dev/null
chmod 500 "$tool/helper"
"$tool/helper"
""".replace(b'EXPECTED',helper_sha.encode())
    subprocess.run(['/bin/sh','-n'],input=launcher,check=True)
    out=io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(data)) as original,tarfile.open(fileobj=out,mode='w') as dst:
        require('scripts/lab-policy-helper-r57' not in original.getnames(),'duplicate helper')
        for item in original:
            if item.name=='main.tf':
                body=render(original.extractfile(item).read().decode())
                item.size=len(body)
                dst.addfile(item,io.BytesIO(body))
            else:
                dst.addfile(item,original.extractfile(item) if item.isfile() else None)
        for suffix,data in [('sh',launcher),('gz',helper)]:
            info=tarfile.TarInfo('scripts/lab-policy-helper-r57.'+suffix)
            info.size=len(data)
            info.mode=0o644
            dst.addfile(info,io.BytesIO(data))
    require(len(out.getvalue()) < 4_000_000,'provisioner message budget')
    return out.getvalue()


def marker(data):
    return folder/('candidate-'+digest(data)[:16]+'.json')


def checked_version(data):
    obj=json.loads(marker(data).read_text())
    require(obj['sha']==digest(data) and obj['original']==initial and obj['verified'] is True,'candidate version drift')
    return str(uuid.UUID(obj['id']))


def stage(session,data):
    def api(path,body=None):
        opts={'data':body,'headers':{'Content-Type':'application/x-tar'}} if path=='files' else {'json':body}
        res=session.request('GET' if body is None else 'POST',t.base+'/api/v2/'+path,timeout=50,allow_redirects=False,**opts)
        require(res.status_code==(200 if body is None else 201),path.split('/')[0]+' HTTP '+str(res.status_code))
        return res.json()
    def active():
        tpl=api('templates/'+template_id)
        require(tpl['name']==cpu and tpl['active_version_id']==initial,'live version drift')
    def values(vid):
        rows=api('templateversions/'+vid+'/variables')
        require(not any(r['sensitive'] for r in rows),'sensitive variable')
        return {v['name']:v['value'] for v in rows}
    def params(vid):
        return {v['name']:v for v in api('templateversions/'+vid+'/rich-parameters')}
    require(any(role['name']=='owner' for role in api('users/me')['roles']),'use designated template owner')
    active()
    values0=values(initial)
    original=params(initial)
    require(set(original)==official and values0.get('enable_exchange')=='true'
            and values0['coder_access_host']=='coder.lab.apple1ab.site','unexpected input')
    job=api('templateversions/'+initial)['job']
    path=marker(data)
    if not path.exists():
        fid=str(uuid.UUID(api('files',data)['hash']))
        result=api('organizations/'+job['organization_id']+'/templateversions',dict(
              template_id=template_id,name='r57-private-'+digest(data)[:12],storage_method='file',
              file_id=fid,provisioner='terraform',tags=job['tags'],
              user_variable_values=[dict(name=k,value=v) for k,v in values0.items()]))
        with path.open('x') as marker_file:
            json.dump(dict(id=result['id'],sha=digest(data),original=initial,verified=False),marker_file)
    obj=json.loads(path.read_text())
    require(obj['sha']==digest(data) and obj['original']==initial,'record mismatch')
    vid=str(uuid.UUID(obj['id']))
    for _ in range(85):
        row=api('templateversions/'+vid)
        status=row['job']['status']
        if status not in ('running','pending'):
            break
        time.sleep(2)
    active()
    require(status=='succeeded' and row['template_id']==template_id,'candidate import '+status)
    require(values(vid)==values0,'input drift')
    options=params(vid)
    require(set(options)==expected and options['personal_image_id']['type']=='string' and
        not options['personal_image_id']['mutable'] and not options['personal_image_id'].get('default_value'),'parameter drift')
    for key in official:
        for field in ('type','mutable','options','default_value','required'):
            require(options[key].get(field)==original[key].get(field),'parameter changed '+key+' '+field)
    obj['verified']=True
    path.write_text(json.dumps(obj))
    print('PASS inactive version',checked_version(data),'one optional private image id. Active CPU version unchanged.')


def main():
    os.umask(0o077)
    require(sys.argv[1:] in (['--build'],['--stage']),'use --build or --stage')
    body=build()
    print('PASS HCL and verified helper',digest(body),len(body))
    if sys.argv[1]=='--stage':
        require(digest(Path(t.trial_support.__file__).read_bytes())=='bc48eebd4491acd00cdf78ca181bc9a0b63e0e327e2182dddfef9b59c8fdc9af','maintenance helper changed')
        with w.login(w.a) as user:
            require(w.read(user)['status']=='stopped','pilot workspace active')
        with t.trial_support.maintenance(r.d) as token, requests.Session() as session:
            session.trust_env=False
            session.headers['Coder-Session-Token']=token
            stage(session,body)


if __name__=='__main__':
    main()
