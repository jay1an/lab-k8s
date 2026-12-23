"""Build a non-default R53 candidate gated to the R44 acceptance account."""
import sys,os,json,tarfile,io,hashlib,uuid,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'scripts/operations'))
import exchange_workspace as w, exchange_rollout as r, exchange_template as t
from exchange_release import require,k
os.umask(0o077)
qa=root/'target/r53-live'
qa.mkdir(exist_ok=True)
require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','context')
def candidate(name):
    src=r.body(name)
    old=json.loads(r.marker(name).read_text())
    require(old['sha']==hashlib.sha256(src).hexdigest(),'source drift')
    owner=str(uuid.UUID(w.b['coder_uuid']))
    require(w.a['username']=='r44qaabf396','pilot')
    # Keep the historical archive reproducible when the environment tool changes.
    tool=subprocess.check_output(['git','show','9513bac9b12e927618fce4ac35c5ef3f69d69eed:deploy/workspace-images/student-env/student_env.py'],cwd=root)
    require(hashlib.sha256(tool).hexdigest()=='b09299473b611468139775f2eab330bf3890e92f73ebbefd514e71d35f709fe8','R53 environment drift')
    # Later template revisions use different Terraform locals.
    fragment=subprocess.check_output(['git','show','310ce76b:deploy/workspace-images/student-env/integration/template-env.tf'],cwd=root,text=True)
    part=fragment[fragment.index('locals {'):fragment.index('# Add these')]
    # Preserve vendor PATH (including CUDA) and avoid shared profile edits.
    script='''            if [ "$CODER_OWNER_ID" = "OWNER" ]; then
              export LAB_ENV_WORKSPACE_ID="$CODER_WORKSPACE_ID"
              export LAB_ENV_IMAGE_DIGEST="${local.lab_env_image_digest}"
              mkdir -m 700 /tmp/lab-student-env
              printf '%s' '${filebase64("${path.module}/scripts/student_env.py")}' | base64 -d > /tmp/lab-student-env/student_env.py
              python3 -IB /tmp/lab-student-env/student_env.py ensure
              activation=$(python3 -IB /tmp/lab-student-env/student_env.py shell)
              eval "$activation"
              test "$VIRTUAL_ENV" -ef "${local.lab_env_current}"
              test -x "$VIRTUAL_ENV/bin/pip"
            fi
'''.replace('"OWNER"','"'+owner+'"')
    if name==r.gpu:
        # R33 Jupyter imports the pinned torch stack through a second .pth.
        # Site directories referenced by lab-base.pth aren't recursively processed.
        gpu=r'''              test "$LAB_ENV_IMAGE_DIGEST" = sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed
              stack=/opt/py313/lib/python3.13/site-packages
              test -f "$stack/torch/__init__.py"
              site="$VIRTUAL_ENV/lib/python3.13/site-packages"
              dest="$site/lab-r33-stack.pth"
              if [ ! -e "$dest" ]; then
                (set -C; printf '%s\n' "$stack" > "$dest")
              fi
              test "$(cat "$dest")" = "$stack"
'''
        script=script.replace('            fi\n',gpu+'            fi\n')
    out=io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(src)) as f,tarfile.open(fileobj=out,mode='w') as dest:
        for item in f:
            if item.name!='main.tf':
                dest.addfile(item,f.extractfile(item) if item.isfile() else None)
                continue
            tf=f.extractfile(item).read().decode()
            needle='            ${coder_agent.workspace.init_script}'
            require(tf.count(needle)==1 and 'name  = "CODER_OWNER_ID"' in tf,'context drift')
            text=(part+tf.replace(needle,script+needle)).encode()
            item.size=len(text)
            dest.addfile(item,io.BytesIO(text))
        item=tarfile.TarInfo('scripts/student_env.py')
        item.size=len(tool)
        dest.addfile(item,io.BytesIO(tool))
    return old,out.getvalue()
def mark(name):
    return qa/(name+'-'+hashlib.sha256(candidate(name)[1]).hexdigest()[:10]+'.json')
def version(name):
    v=json.loads(mark(name).read_text())
    old,data=candidate(name)
    require(v['original']==old['id'] and v['sha']==hashlib.sha256(data).hexdigest(),'candidate drift')
    return v['id']
if __name__=='__main__':
    name={'cpu':r.cpu,'gpu':r.gpu}[sys.argv[1]]
    old,data=candidate(name)
    if name==r.gpu: require((qa/'cpu-pass').read_text()==version(r.cpu),'CPU acceptance')
    with t.trial_support.maintenance(r.d) as token:
        t.stage(token,data,dict(r.old[name],new_version=old['id']),mark(name),name,'r53-qa-',existing_exchange=True)
