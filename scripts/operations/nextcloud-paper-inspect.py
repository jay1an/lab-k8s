"""Read-only archive contract hints. Never execute the watcher or print arbitrary source strings."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys

BASE = Path('/opt/research-archive/scripts')
DATA = Path('/mnt/nas/research-archive/nextcloud-data')
WORDS = set("""
archive archive-ro archive-store research-archive staging stage inbox incoming upload uploads
submission submissions submit submitted approved pending ready done processed immutable final
archive-receive lab_papers papers thesis theses __groupfolders nextcloud-data files versions
trash trashbin data manifest.json manifest.sha256 manifest checksum checksums sha256sum
sha256 sha256sums sha256sums.txt receipt receipt.json receipts metadata.json metadata
batch batches year date timestamp mtime owner status submission_id owner_id archived_by
mkdir mv cp find rsync chmod chown chattr lsattr flock sleep touch test stat cp tree
rm rmdir unlink rename replace move copy copytree copy2 os pathlib shutil glob rglob iterdir
walk isdir isfile is_dir is_file exists read_text write_text json dumps loads open
docker exec php occ files:scan echo printf basename dirname realpath sort grep awk sed
while for in do if then else elif fi done continue return exit source bash python3 python
maxdepth mindepth type name iname mmin mtime newer print0 delete exclude include
archive-watch.sh verify-archive.sh scripts opt mnt nas
""".split())
LEX = re.compile(r'[a-zA-Z_][\w:.-]*|%[YmdHMS]|\d+')
PRIVATE = re.compile(r'password|secret|passwd|token|credential|webhook|https?://|authorization|api[_-]?key|smtp',re.I)


def outline(text):
    # Only fixed words and small numeric arguments to known operators can leave the host.
    for n,line in enumerate(text.splitlines(),1):
        if line.lstrip().startswith('#') or PRIVATE.search(line):
            continue
        terms=[]
        for word in LEX.findall(line):
            key=word.lower().rstrip('.:')
            if key in WORDS or word in ('%Y','%m','%d','%H','%M','%S'):
                terms.append(key if not word.startswith('%') else word)
            elif word.isdigit() and len(word)<=3 and terms and terms[-1] in (
                    'maxdepth','mindepth','mmin','mtime','sleep','__groupfolders'):
                terms.append(word)
        if terms and set(terms)-{'if','then','fi','done','do','in','else','return','exit','os','for'}:
            yield str(n)+' '+' '.join(terms)


def main():
    if os.geteuid()!=0:
        raise SystemExit('Run with sudo on control node')
    for job,script in [('watch','archive-watch.sh'),('verify','verify-archive.sh')]:
        unit='research-archive-'+job
        timer=subprocess.check_output(['/usr/bin/systemctl','is-active',unit+'.timer'],text=True,timeout=10)
        result=subprocess.check_output(['/usr/bin/systemctl','show',unit+'.service','-p','Result','--value'],
                                       text=True,timeout=10)
        path=BASE/script
        if path.resolve(strict=True)!=path or not path.is_file() or path.stat().st_size>1048576:
            raise RuntimeError('Unexpected archive script')
        raw=path.read_bytes()
        print(job,timer.strip(),result.strip(),'source digest',hashlib.sha256(raw).hexdigest()[:16])
        print('Static keywords by line, not an execution trace')
        print(*list(outline(raw.decode(errors='replace')))[:90],sep='\n')
    if DATA.resolve(strict=True)!=DATA:
        raise RuntimeError('Unexpected storage')
    for rel in ('__groupfolders','lab_papers','lab_papers/archive-receive'):
        print(rel,'present', (DATA/rel).is_dir())
    print('Read-only check complete. No documents read or jobs started.')


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        sys.exit('Inspection incomplete: '+type(exc).__name__)
