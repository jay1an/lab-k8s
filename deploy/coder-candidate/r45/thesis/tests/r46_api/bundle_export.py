#!/usr/bin/env python3
"""Isolated test worker: call W1 export_versions for requested versions and zip result."""
import json, os, sys, tempfile, zipfile
from pathlib import Path
job=json.loads(Path(sys.argv[1]).read_text())
w1=Path(job['w1Source'])
sys.path.insert(0,str(w1/'deploy/platform/nextcloud'))
from paper_archive.export import export_versions
with tempfile.TemporaryDirectory(dir=str(Path(job['output']).parent)) as tmp:
    out=Path(tmp)/'export'
    export_versions(job['archiveRoot'], job['items'], str(out))
    target=Path(job['output']); stage=Path(str(target)+'.tmp')
    with zipfile.ZipFile(stage,'w',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.rglob('*')):
            if p.is_file(): z.write(p,p.relative_to(out).as_posix())
    os.replace(stage,target)
