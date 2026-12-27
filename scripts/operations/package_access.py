"""Build a small offline-distributable copy of labctl access. No site packages."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import sys
from zipfile import ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from r71.versions import PORTAL_DIGEST, PORTAL_REVISION, PORTAL_SERIES


def client():
    if not (re.fullmatch(r'manifest:[a-f0-9]{64}', PORTAL_DIGEST)
            and re.fullmatch(r'r[0-9]+[a-z]?', PORTAL_SERIES)
            and re.fullmatch(r'[a-f0-9]{40}', PORTAL_REVISION)):
        raise ValueError('invalid portal version')
    # Explicit allowlist. Do not include the rest of the operations tree, the
    # cluster inventory, operator files, credentials or any release evidence.
    pins = f'PORTAL_DIGEST = {PORTAL_DIGEST!r}\nPORTAL_REVISION = {PORTAL_REVISION!r}\n'
    pins += f'PORTAL_SERIES = {PORTAL_SERIES!r}\n'
    result = BytesIO()
    with ZipFile(result, 'w') as archive:
        archive.writestr(ZipInfo('__main__.py'), 'from lab_health.edge import main\nraise SystemExit(main())\n')
        archive.writestr(ZipInfo('r71/__init__.py'), '')
        archive.writestr(ZipInfo('r71/versions.py'), pins)
        for name in ('lab_health/__init__.py', 'lab_health/edge.py', 'lab_health/report.py'):
            archive.writestr(ZipInfo(name), (HERE / name).read_bytes())
    return result.getvalue()


def package(directory):
    data = client()
    directory.mkdir(parents=True, exist_ok=True)
    # A checker update can ship independently of the portal it verifies.
    name = f"lab-access-{PORTAL_SERIES}-{sha256(data).hexdigest()[:12]}.pyz"
    path = directory / name
    try:
        with path.open('xb') as out:
            out.write(data)
    except FileExistsError:
        if path.is_symlink() or not path.is_file() or path.read_bytes() != data:
            raise FileExistsError(f'{path} already exists with different content') from None
    return path


if __name__ == '__main__':
    print(package(HERE.parents[1] / 'target'))
