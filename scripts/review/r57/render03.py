"""Run in a disposable combined checkout. No cluster, credentials or real template archive needed."""
import subprocess, sys
from pathlib import Path
sys.path.insert(0, 'deploy/workspace-images/personal-runtime')
from render_r57 import patch_main
src=subprocess.check_output(['git','show','310ce76b:deploy/coder-pilot/workspace/main.tf'],text=True)
stage=Path(sys.argv[1]).read_text()
gpu=stage.split("gpu=r'''",1)[1].split("'''",1)[0]
anchor='data "coder_parameter" "memory"'
assert anchor in src
bad=[]
for pool, lines in [('cpu',''),('t4',gpu)]:
    # Mirror the inline environment digest and shell fragment from R53/R54.
    inline='locals {\n lab_env_digest_hex = element(split("@sha256:", local.workspace_image), 1)\n command = <<-EOT\n'+lines+'echo done\nEOT\n}\n'
    out=patch_main(inline+src)
    result=subprocess.run(['terraform','fmt','-no-color','-'],input=out,text=True,capture_output=True)
    if result.returncode:
        bad.append(pool+' HCL: '+result.stderr[:140])
    if 'name  = "LAB_ENV_PERSONAL_IMAGE_ID"' not in out:
        bad.append(pool+' missing personal ID env')
    if 'element(split("@sha256:", local.workspace_image)' in out:
        bad.append(pool+' wrong digest')
if bad: raise SystemExit('\n'.join(bad))
print('PASS CPU/T4 syntax and embedded digest')
