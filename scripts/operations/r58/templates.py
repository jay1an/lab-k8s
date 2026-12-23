"""Install the terminal helper in each new workspace. Keep both previous active versions for rollback."""
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import uuid
from pathlib import Path

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import services as svc
from services import tpl, require, k
src=tpl.src
r=tpl.r
root=tpl.root
folder=svc.build.target/'templates'
digest=tpl.digest
helper=root/'deploy/workspace-images/student-env/lab_train.py'
tool_sha='7c0fd6da07b2d3ccca90d8dca5faf6747c97edc2dfa4401e27affcf2f2d117cb'
pins={r.cpu:'e0d74283143445e78d767e832e452f0d6979c7d5a8d3e57a332efca0865643a8',
      r.gpu:'e9bc3dc1651dac2c05c000f764086f5bcb6d4a57ce730f7726d06a0aedf1751a'}
names={'cpu':('CPU 核数','支持小数，例如 0.5。',2),
       'memory':('内存（GiB）','',3),
       'environment':('基础环境','',1),
       'host':('计算节点','',6),
       'gpu_count':('显卡数量','',4),
       'gpu_type_id':('显卡型号','',5)}
script=r"""              mkdir -m 700 /tmp/lab-student-env/bin
              printf '%s' '${filebase64("${path.module}/scripts/lab_train.py")}' | base64 -d > /tmp/lab-student-env/lab_train.py
              printf '%s  %s\n' 'HELPER_SHA' /tmp/lab-student-env/lab_train.py | sha256sum -c - >/dev/null
              printf '%s\n' '#!/bin/sh' 'exec python3 -IB /tmp/lab-student-env/lab_train.py "$@"' > /tmp/lab-student-env/bin/lab
              chmod 500 /tmp/lab-student-env/bin/lab
              export PATH="$PATH:/tmp/lab-student-env/bin"
""".replace('HELPER_SHA',tool_sha)


def render(tf,name):
    anchor='              test -x "$VIRTUAL_ENV/bin/pip"\n'
    require(tf.count(anchor)==1 and tf.count('export PATH="/tmp/coder-bin:$PATH"')==1 and
            'lab_train.py' not in tf,'unexpected workspace activation')
    tf=tf.replace(anchor,anchor+script)
    # Values and validation are unchanged. Order the fields and name the real tools.
    for param,(title,description,order) in names.items():
        if param=='gpu_type_id' and name==r.cpu:
            continue
        start=tf.index('data "coder_parameter" "'+param+'" {')
        end=tf.index('\n}',start)
        block=tf[start:end]
        block,count=re.subn(r'(?m)^  display_name = ".+"\n  description  = ".*"\n',
                              '  display_name = "'+title+'"\n  description  = "'+description+'"\n',block)
        require(count==1,'unexpected parameter '+param)
        block=re.sub(r'(?m)^  order + = \d+\n','',block)
        block=block.replace('  mutable      = false\n','  mutable      = false\n  order        = '+str(order)+'\n')
        require(block.count('  order ')==1,'order '+param)
        if param=='environment':
            labels={'cpu-dev-diagnostics-r26':'JupyterLab + VS Code','cpu-vscode-web-v4-145-2':'VS Code',
                    'gpu-t4-pytorch-r33':'PyTorch 2.7 · CUDA 12.8'}
            block=block.replace('name  = "环境 ${option.value}"','name  = lookup('+json.dumps(labels,ensure_ascii=False)+', option.value, option.value)')
        if param=='host':
            block=block.replace('由 Kubernetes 选择任一可用节点。','使用当前可用的节点。')
        if param=='gpu_type_id':
            block=block.replace('name  = option.value','name  = option.value == "tesla-t4-16gb" ? "NVIDIA T4" : option.value')
        tf=tf[:start]+block+tf[end:]
    result=subprocess.run([root.parent/'toolchain/bin/terraform','fmt','-no-color','-'],input=tf.encode(),capture_output=True)
    require(result.returncode==0,'Terraform formatting failed '+result.stderr.decode()[:120])
    return result.stdout


def build(name):
    old=src.build(name)
    # Reproduce the original R58 bundle even when the current CLI has moved on.
    tool=subprocess.check_output(['git','show','0fc29e2e63a72ab3e82bf4fcadb9aa504f684db3:'+str(helper.relative_to(root))],cwd=root)
    require(digest(old)==pins[name] and digest(tool)==tool_sha,'unverified template or helper')
    result=io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(old)) as f,tarfile.open(fileobj=result,mode='w') as dst:
        require(f.getnames().count('main.tf')==1 and 'scripts/lab_train.py' not in f.getnames(),'unexpected tar')
        for item in f:
            if item.name=='main.tf':
                data=render(f.extractfile(item).read().decode(),name)
                item.size=len(data)
                dst.addfile(item,io.BytesIO(data))
            else:
                dst.addfile(item,f.extractfile(item) if item.isfile() else None)
        info=tarfile.TarInfo('scripts/lab_train.py')
        info.mode=0o644
        info.size=len(tool)
        dst.addfile(info,io.BytesIO(tool))
    return result.getvalue()


def marker(name):
    return folder/(name+'-'+digest(build(name))[:14]+'.json')


def version(name):
    data=json.loads(marker(name).read_text())
    require(data['original']==src.version(name) and data['sha']==digest(build(name)),'candidate drift')
    return str(uuid.UUID(data['id']))


def previous():
    return {n:dict(r.old[n],new_version=src.version(n)) for n in pins}


def maintenance():
    require(digest(Path(tpl.t.trial_support.__file__).read_bytes())=='bc48eebd4491acd00cdf78ca181bc9a0b63e0e327e2182dddfef9b59c8fdc9af','maintenance version')
    return tpl.t.trial_support.maintenance(r.d)


def stage():
    svc.pin.first.owner()
    svc.pin.verify()
    with maintenance() as token:
        for name in pins:
            tpl.t.stage(token,build(name),previous()[name],marker(name),name,'r58-training-',existing_exchange=True)
            print(name,'candidate',version(name))


if __name__=='__main__':
    os.umask(0o077)
    require(sys.argv[1:] in (['--build'],['--stage']),'choose --build or --stage')
    require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','context')
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    for name in pins:
        print(name,'template SHA-256',digest(build(name)))
    if sys.argv[1]=='--stage':
        stage()
