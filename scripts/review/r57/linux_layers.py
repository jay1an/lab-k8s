"""R57 static compatibility checks. No extraction to rootfs, container execution or network."""
import argparse
import io
from pathlib import Path
import sys
import tarfile
import tempfile

central = Path(__file__).resolve().parents[3]
parser = argparse.ArgumentParser()
parser.add_argument('--part', choices=['ingest','runtime','joint'], default='joint')
parser.add_argument('--official',action='store_true')
args = parser.parse_args()
base = Path.cwd() / 'deploy/workspace-images'
sys.path[:0] = [str((base if (base / folder).exists() else central / 'deploy/workspace-images') / folder)
                for folder in ('personal-ingest','personal-runtime')]
import imagecheck
import sample_image
import oci

def fixture(path, case):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode='w') as t:
        def add(name):
            sample_image._tar_add(t,name,b'fixture',0o755)
        def link(name,dest,kind=tarfile.SYMTYPE):
            m=tarfile.TarInfo(name)
            m.type,m.linkname=kind,dest
            t.addfile(m)
        if case=='root-dir':
            directory=tarfile.TarInfo('.')
            directory.type=tarfile.DIRTYPE
            directory.mode=0o755
            t.addfile(directory)
        if case=='root-file':
            add('.')
        if case=='root-link':
            link('.', 'bin/sh')
        if case=='merged':
            link('bin','usr/bin')
            add('usr/bin/dash')
            link('usr/bin/sh','dash')
        elif case=='dot-prefix':
            add('./bin/sh')
        else:
            add('bin/sh')
        if case=='relative':
            add('usr/lib/os-release')
            link('etc/os-release','../usr/lib/os-release')
        if case=='simple':
            link('usr/bin/python3','python3.13')
            add('usr/bin/python3.13')
        if case=='hard':
            add('usr/bin/tool')
            link('usr/bin/tool2','usr/bin/tool',tarfile.LNKTYPE)
        if case=='escape':
            link('etc/bad','../../outside')
    layer=out.getvalue()
    return imagecheck.make_oci_archive(path,sample_image.image_config([layer]),[('layer',layer)])[0]

def check(case,d):
    path=d/'tiny.tar'
    if case=='official':
        path=central/'target/prepare-development-r26/compute-r26/images/cpu-dev-diag.oci.tar'
        if args.part=='runtime':
            raise SystemExit('official requires the normalized ingest output, use --part joint')
    else:
        digest=fixture(path,case)
    if args.part!='runtime':
        limits=imagecheck.Limits(max_archive_bytes=2<<30,max_unpacked_bytes=8<<30,
                                 max_layer_bytes=4<<30,max_files=300000)
        result=imagecheck.validate_and_normalize_archive(path,d/'validate',limits)
        path,digest=result.archive_path,result.digest
    if args.part!='ingest':
        oci.verify_archive(path,digest)

failures=0
for case in ['plain','simple','hard','relative','merged','escape','root-dir','dot-prefix','root-file','root-link']+(['official'] if args.official else []):
    with tempfile.TemporaryDirectory() as tmp:
        try:
            check(case,Path(tmp))
        except (imagecheck.ImageError,oci.ImageError) as error:
            rejected=True
            detail=str(error)
        else:
            rejected=False
            detail='accepted'
        ok=rejected==(case in ('escape','root-file','root-link'))
        failures+=int(not ok)
        print('PASS' if ok else 'FAIL',args.part,case,detail,flush=True)
sys.exit(int(failures>0))
