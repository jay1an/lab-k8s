"""Restore only protected papers from a complete Cloud daily backup into private RAM.

A separate directory proves readability, not an independent backup site. No
live files are changed, services started, or paper identifiers printed.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from hashlib import sha256
import argparse
import gzip
import json
import os
from pathlib import Path
import re
import resource
import runpy
import shutil
import sys
import tarfile
import tempfile

OPS = Path(__file__).resolve().parent
PREFIX = 'manifests/lab-papers-v2'
GIB = 1024 ** 3


class RecoveryCheck(ValueError):
    """Only fixed operator diagnostics may be printed. Never include a paper path."""


def require(ok, reason):
    if not ok:
        raise RecoveryCheck(reason)


def restore_members(stream, output, budget):
    """Restore only ordinary directories and files under the approved tree.

    Skip all other Cloud roots without extracting them or following links.
    The receiver audits the restored bytes before we compare live receipts.
    """
    output.mkdir(mode=0o700)
    present, size = set(), 0
    with gzip.GzipFile(fileobj=stream, mode='rb') as source:
        with tarfile.open(mode='r|', fileobj=source) as archive:
            for member in archive:
                if member.name == PREFIX:
                    require(member.isdir(), 'unexpected archive root')
                    continue
                if not member.name.startswith(PREFIX + '/'):
                    continue
                path = member.name[len(PREFIX)+1:]
                parts = path.split('/')
                require(not any(p in ('', '.', '..') for p in parts) and path not in present,
                        'invalid or repeated archive entry')
                if parts[0] in {'.lock', 'staging', 'locked'}:
                    continue
                present.add(path)
                require(len(present) <= 250000, 'too many entries for RAM drill')
                target = output.joinpath(*parts)
                if member.isdir():
                    target.mkdir(parents=True, mode=0o700, exist_ok=True)
                    continue
                require(member.isfile() and not member.issparse() and member.size >= 0, 'unexpected archive entry')
                size += member.size
                require(size <= budget, 'insufficient RAM for this archive')
                target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
                with archive.extractfile(member) as src, target.open('xb') as dst:
                    shutil.copyfileobj(src, dst, 1024*1024)
                require(target.stat().st_size == member.size, 'partial restore')
        # Consume the gzip trailer and the entire authenticated stream even
        # if the target appears early in the archive.
        while source.read(1024*1024):
            pass
    require('by-year' in present and 'receipts' in present, 'paper archive absent from backup')


def restore(folder, key, info, recover, output, budget):
    require(not os.path.lexists(output), 'restore target already exists')
    # Never publish partially authenticated data, even if the last
    # verification fails after every selected file has been extracted.
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='.verifying-') as tmp:
        tree = Path(tmp) / 'papers'
        _stream(folder, key, info, recover, tree, budget)
        tree.rename(output)


def _stream(folder, key, info, recover, tree, budget):
    read_fd, write_fd = os.pipe()
    with ThreadPoolExecutor(max_workers=1) as pool:
        def send():
            with os.fdopen(write_fd, 'wb') as stream:
                recover(folder, key, 'files', info, stream)
        result = pool.submit(send)
        with os.fdopen(read_fd, 'rb') as source:
            restore_members(source, tree, budget)
        result.result()  # whole-stream digest, not just authentication of individual chunks


def verify(copy, original, archive_store):
    """Every receipt must match the live one, including each file's digest and size."""
    store = archive_store('', copy)
    report = store.verify_archive()
    require(report['ok'], 'archive or receipt failed verification')
    receipts = set()
    for tree in (copy, original):
        require(tree.resolve(strict=True) == tree, 'unexpected archive path')
        folder = tree / 'receipts'
        require(folder.is_dir() and not folder.is_symlink(), 'receipt folder missing')
        entries = {p.relative_to(tree) for p in folder.glob('*/v*.json')}
        if tree == copy:
            receipts = entries
        else:
            require(receipts == entries, 'latest backup does not cover every current receipt')
    require(len(receipts) == report['checked'], 'incomplete receipt inventory')
    files = total = 0
    for rel in sorted(receipts):
        live = original / rel
        require(live.resolve(strict=True) == live and live.is_file(), 'unexpected live receipt')
        raw = (copy / rel).read_bytes()
        require(live.read_bytes() == raw, 'receipt differs from live archive')
        receipt = json.loads(raw)
        manifest = store.manifest_path(receipt['paperId'], receipt['version'])
        data = manifest.read_bytes()
        require(sha256(data).hexdigest() == receipt['manifestSha256'], 'receipt manifest mismatch')
        # verify_archive has read and hashed every declared file, checked the
        # inventories, and verified receipt, protected copy, event and index.
        items = json.loads(data)['files']
        total += sum(item['size'] for item in items)
        files += len(items)
    return len(receipts), files, total


def select_daily(daily):
    """Read the newest finished manifest. Never silently skip a damaged daily."""
    b = daily['b']
    dest = daily['dest']
    require(dest.resolve(strict=True) == dest and dest.is_dir(), 'unexpected backup root')
    candidates = [p for p in dest.iterdir() if re.fullmatch(r'[0-9]{8}T[0-9]{12}', p.name)
                  and not p.is_symlink() and p.is_dir() and (p / 'manifest.aes').is_file()]
    require(candidates, 'missing backup')
    folder = max(candidates)
    stamp = folder.name
    created = datetime.strptime(stamp, b['STAMP']).replace(tzinfo=b['TZ'])
    require(0 <= (datetime.now(b['TZ']) - created).total_seconds() <= 30*3600, 'unexpected daily backup age')
    require(not (folder / 'manifest.aes').is_symlink(), 'unexpected manifest link')
    key = daily['derive'](stamp)
    meta = json.loads(b['decrypt'](key, folder / 'manifest.aes'))
    require(meta['stamp'] == stamp and meta['frozen'] is False, 'expected a daily backup')
    files = meta.get('files')
    require(isinstance(files, list) and len(files) == 2 and type(files[0]) is int and files[0] > 0
            and isinstance(files[1], str) and re.fullmatch('[a-f0-9]{64}', files[1]),
            'invalid daily files manifest')
    return folder, key, files


def latest():
    require(os.uname().nodename == 'lab-control-01' and os.geteuid() == 0
            and sys.flags.isolated and sys.dont_write_bytecode, 'run from 01 as operator with python3 -IB')
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    daily = runpy.run_path(str(OPS / 'control02/cloud_daily.py'))
    b = daily['b']
    b['check_nas']()
    source = daily['nas'] / PREFIX
    require(source.resolve(strict=True) == source and (source / 'receipts').is_dir()
            and not (source / 'receipts').is_symlink(), 'unexpected archive root')
    if not any((source / 'receipts').glob('*/v*.json')):
        print('WAIT no formal receipts. No restore or independent backup claimed.')
        return 2
    folder, key, files = select_daily(daily)
    path = Path('/dev/shm')
    require(b['run'](['/usr/bin/findmnt', '-n', '-T', str(path), '-o', 'FSTYPE']).strip() == b'tmpfs'
            and len(Path('/proc/swaps').read_text().splitlines()) == 1, 'unswapped RAM required')
    available = int(re.search(r'^MemAvailable:\s+(\d+) kB', Path('/proc/meminfo').read_text(), re.M)[1])*1024
    budget = min(available // 4, shutil.disk_usage(path).free // 2, 8*GIB)
    require(budget >= GIB, 'low free memory')
    sys.path.insert(0, str(OPS.parents[1] / 'deploy/platform/nextcloud'))
    from paper_archive.archive import ArchiveStore
    with tempfile.TemporaryDirectory(dir=path, prefix='lab-paper-restore-') as directory:
        target = Path(directory) / 'archive'
        restore(folder, key, files, daily['cloud']['recover'], target, budget)
        counts = verify(target, source, ArchiveStore)
        require(counts[0] > 0, 'empty restore')
    print('PASS daily', folder.name, 'versions/files/bytes', *counts, 'RAM copy removed. Same NAS.')
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--latest', action='store_true', required=True)
    parser.parse_args()
    try:
        sys.exit(latest())
    except RecoveryCheck as error:
        sys.exit('Paper recovery incomplete. ' + str(error))
    except Exception as error:
        sys.exit('Paper recovery incomplete (' + type(error).__name__ +
                 '). Check the daily backup, receipt coverage, memory and archive audit.')
