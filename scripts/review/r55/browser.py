"""Only the R44 QA identity. Session stays in memory, no credentials in args."""
import sys,json,subprocess,os
from pathlib import Path
root=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'scripts/operations/r54'))
from online import r,w,version,require
require(w.a['username']=='r44qaabf396','QA')
with w.login(w.a) as s:
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import trial
    if "--trial" in sys.argv:require(not trial.inventory(s),"already exists")
    cookies=[dict(name=c.name,value=c.value,url='https://coder.lab.apple1ab.site',secure=True) for c in s.cookies if c.domain.lstrip('.') in ('coder.lab.apple1ab.site','lab.apple1ab.site')]
    items=json.loads((root/'contracts/R53-WORKSPACE-IMAGES.example.json').read_text())['items']
    for it in items:it['template_version_id']=version(it['template_slug'])
    subprocess.run(['node',Path(__file__).with_suffix('.cjs'),*sys.argv[1:]],cwd=root,input=json.dumps(dict(cookies=cookies,items=items)),text=True,timeout=110,check=True)
    if "--trial" in sys.argv:trial.finish(s)
