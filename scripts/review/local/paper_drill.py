"""Synthetic papers only. No live archive paths, backup keys or database."""
from io import BytesIO
import json
from pathlib import Path
import runpy
import secrets
import sys
from zipfile import ZipFile

from .cloud_instance import CLOUD
from .paper_checks import check

OPS = Path(__file__).resolve().parents[2] / 'operations'
sys.path[:0] = [str(CLOUD), str(OPS)]
from paper_archive.archive import ArchiveStore
from paper_archive.backup import BackupAdapter
import paper_recovery as recovery


def interrupt_receive(app, student, queued):
    """Approval alone must never be reported as successful archival."""
    pid, version = queued['id'], queued['version']
    store = ArchiveStore(app.queue, app.archive)
    source = app.queue / pid / f'v{version}' / 'files' / '02-原始数据/实验.csv'
    parked = source.rename(app.root / 'drill.csv')
    try:
        report = store.process_queue()
        check(report['failed'] == 1 and not report['archived'], 'incomplete batch accepted')
        check(not store.receipt_path(pid, version).exists(), 'premature receipt')
        check(student.call('/papers/' + pid)['state'] == 'failed', 'missing materials hidden from student')
    finally:
        parked.rename(source)
    print('PASS interrupted receive, no premature receipt, student sees failure')


def restore_daily(app):
    """Use the production tar flags, encryption, readback and recovery on ephemeral data."""
    daily = runpy.run_path(str(OPS / 'control02/cloud_daily.py'))
    key = secrets.token_bytes(32)
    folder = app.root / 'synthetic-daily'
    folder.mkdir(mode=0o700)
    decoy = app.root / 'nextcloud-data'
    decoy.mkdir()
    (decoy / 'unrelated.txt').write_bytes(b'not part of any paper')
    tar = ['/usr/bin/tar', '--one-file-system', '--acls', '--xattrs', '--numeric-owner',
           '--transform=s|^archive|manifests/lab-papers-v2|', '-czf', '-', '-C', str(app.root),
           'nextcloud-data', 'archive']
    info = daily['archive'](tar, folder, key, 'files')
    recover = daily['cloud']['recover']
    target = app.root / 'restored-daily'
    limit = 16 * 1024**2
    for bad, budget, error in (([info[0], '0'*64], limit, 'NAS contents changed'),
                               (info, 1, 'insufficient RAM')):
        try:
            recovery.restore(folder, key, bad, recover, target, budget)
        except (ValueError, RuntimeError) as exc:
            check(error in str(exc), 'unexpected recovery error')
        else:
            raise AssertionError('incomplete restore accepted')
        check(not target.exists(), 'partial restore published')
    recovery.restore(folder, key, info, recover, target, limit)
    check(not (target / 'nextcloud-data').exists(), 'unrelated data restored')
    return target


def verify_restore(app, student, paper, expected):
    pid, version = paper['id'], paper['version']
    check(not ArchiveStore('', app.archive).failure_path(pid, version).exists(), 'stale failure')
    daily = restore_daily(app)
    secondary = app.root / 'secondary'
    secondary.mkdir(mode=0o700)
    adapter = BackupAdapter(app.archive, secondary, 'fixture', 'test', simulated=True)
    status = adapter.backup()
    check(status['backupStatus'] == 'simulated', 'simulation treated as independent backup')
    copy = app.root / 'restored-secondary'
    adapter.restore(secondary / 'snapshots' / status['lastSnapshot'], copy)
    selection = {'paperId': pid, 'version': version}
    bundle = student.call('/export', params=selection, download=True)
    with ZipFile(BytesIO(bundle)) as data:
        for tree in (copy, daily):
            counts = recovery.verify(tree, app.archive, ArchiveStore)
            check(counts == (1, len(expected), sum(map(len, expected.values()))), 'restore totals differ')
            restored = ArchiveStore('', tree)
            raw = restored.manifest_path(pid, version).read_bytes()
            batch = restored.batch_path(json.loads(raw))
            check((batch / 'manifest.json').read_bytes() == raw, 'manifest bytes changed')
            for name, content in expected.items():
                check((batch / name).read_bytes() == content == data.read(name), 'restored bytes differ')
    print('PASS encrypted Cloud daily format and simulated copy, receipt, ZIP and original bytes',
          *counts, 'versions/files/bytes. Synthetic files only.')
