"""Collect filtered control-flow excerpts locally from two pinned service scripts, never user data."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

BASE = Path('/opt/research-archive/scripts')
ROOT = Path(__file__).resolve().parents[2]
SOURCES = {
    'archive-watch.sh': ('baed838bbeefd8527b5483d55fb02953ab6dd1b6b17efbfc7ff1b09122e8eb7b', ((8,21),(25,89),(94,190))),
    'verify-archive.sh': ('0637556b5c34cf6a', ((5,8),(11,46))),
}
PRIVATE = re.compile(r'passw|passwd|secret|credential|token|api[_-]?key|authorization|webhook|smtp|'
                     r'private.key|://|@\w+\.|(?:\d{1,3}\.){3}\d{1,3}|[a-zA-Z0-9+/=_-]{32,}|'
                     r'\b(?:curl|wget|ssh|docker|env|source)\b|\.env\b', re.I)


def select(text, ranges):
    result={}
    for n,line in enumerate(text.splitlines(),1):
        if not any(lo<=n<=hi for lo,hi in ranges):
            continue
        if not line.strip() or line.lstrip().startswith('#') or PRIVATE.search(line):
            continue
        # Keep shell parameter expansion but drop trailing explanatory comments.
        result[str(n)]=re.split(r'\s+#',line,1)[0][:420]
    return result


def collect(base=BASE, sources=SOURCES):
    excerpts={}
    for name,(prefix,ranges) in sources.items():
        path=base/name
        if path.resolve(strict=True)!=path or not stat.S_ISREG(path.stat().st_mode) or path.stat().st_size>1048576:
            raise RuntimeError('Unexpected source')
        data=path.read_bytes()
        if not hashlib.sha256(data).hexdigest().startswith(prefix):
            raise RuntimeError('Source changed, no export')
        excerpts[name]=select(data.decode(),ranges)
    return excerpts


def save(output, excerpts):
    if output.resolve(strict=True)!=output or output.stat().st_uid!=os.getuid():
        raise RuntimeError('Unexpected private target')
    os.umask(0o077)
    folder=Path(tempfile.mkdtemp(prefix='paper-contract-',dir=output))
    with (folder/'contract.json').open('x',encoding='utf8') as writer:
        json.dump(excerpts,writer,ensure_ascii=False,indent=2)
    return folder


def main():
    uid=int(os.environ.get('SUDO_UID','0'))
    gid=int(os.environ.get('SUDO_GID','0'))
    if os.geteuid()!=0 or uid<=0 or gid<=0 or uid!=ROOT.stat().st_uid:
        raise RuntimeError('Use sudo as checkout owner')
    excerpts=collect()
    os.setgroups([])
    os.setgid(gid)
    os.setuid(uid)
    folder=save(ROOT/'target',excerpts)
    print('PASS: matched both archive scripts, filtered local copy in target/'+folder.name)
    print('No service or NAS changes. Do not paste the file.')


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        raise SystemExit(str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__) from None
