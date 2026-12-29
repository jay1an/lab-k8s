"""One-minute workspace traffic and already-mounted disk readings on 01."""
from contextlib import closing
from datetime import datetime
from functools import cache
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import time

if __package__:
    from . import disk_projection, mounted
else:
    # The installed copy is a single deterministic zip application.
    if not globals().get('__loader__') or not hasattr(__loader__, 'archive'):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    import disk_projection
    import mounted

DATABASE = Path.home() / '.local/state/lab-workspace-traffic/rates.sqlite3'
CONTEXT = 'kubernetes-admin@lab-gpu-cloud'
DAY = 86400


def query(*args):
    cmd = ['/usr/bin/kubectl', '--context', CONTEXT, '--request-timeout=7s', 'get', *args]
    return json.loads(subprocess.check_output(cmd, timeout=12, stderr=subprocess.DEVNULL))


def observed_time(value, now, limit):
    """Ignore one bad measurement, not the other workspaces on its node."""
    if not isinstance(value, str):
        return None
    try:
        measured = datetime.fromisoformat(value)
        if measured.tzinfo is None:
            return None
        stamp = int(measured.timestamp())
    except (ValueError, OverflowError, OSError):
        return None
    return stamp if -5 <= now - stamp <= limit else None


def counter(value):
    return type(value) is int and 0 <= value < 2**63  # SQLite INTEGER, excluding bool


def home_space(pod, now):
    """Return free percentages for this owner's Home only. Kubelet may omit new mounts."""
    ns = pod['podRef']['namespace']
    name = 'home-' + ns.removeprefix('coder-u-').replace('-', '')
    volumes = pod.get('volume')
    if not isinstance(volumes, list):
        return None
    for volume in volumes:
        if not isinstance(volume, dict) or volume.get('name') != 'home':
            continue
        ref = volume.get('pvcRef')
        if not isinstance(ref, dict) or ref.get('name') != name or ref.get('namespace') != ns:
            continue
        if observed_time(volume.get('time'), now, 180) is None:
            continue
        values = [volume.get(k) for k in ('availableBytes', 'capacityBytes', 'inodesFree', 'inodes')]
        if not all(map(counter, values)):
            continue
        available, capacity, free, total = values
        if capacity and total and available <= capacity and free <= total:
            return 100 * available / capacity, 100 * free / total


def network_sample(net, now):
    if not isinstance(net, dict):
        return None
    stamp = observed_time(net.get('time'), now, 90)
    rx, tx = net.get('rxBytes'), net.get('txBytes')
    if stamp is not None and counter(rx) and counter(tx):
        return stamp, rx, tx


def counters(pods, read_stats, now):
    by_node = {}
    for pod in pods:
        meta = pod['metadata']
        labels = meta['labels']
        if (labels.get('app') != 'coder-workspace' or labels.get('lab.example/managed-by') != 'lab-runtime'
                or not labels.get('lab.example/workspace-id') or not labels.get('lab.example/owner-id')
                or meta['namespace'] != 'coder-u-' + labels['lab.example/owner-id']
                or meta.get('deletionTimestamp') or pod['status']['phase'] != 'Running'):
            continue
        node = pod['spec']['nodeName']
        by_node.setdefault(node, set()).add((meta['namespace'], meta['uid']))

    result = {}
    # Two workspaces can share one Home. A missing observation must not be
    # mistaken for a healthy drive, nor counted twice in the pressure totals.
    homes = {ns: None for group in by_node.values() for ns, _ in group}
    for node, wanted in by_node.items():
        if not node.startswith('lab-t4-') or not node.removeprefix('lab-t4-').isdigit():
            raise ValueError('unexpected workspace node')
        try:
            stats = read_stats(node)
        except (subprocess.SubprocessError, json.JSONDecodeError):
            continue  # The running/sampled difference is reported by doctor.
        if not isinstance(stats, list):
            continue
        for pod in stats:
            ref = pod.get('podRef') if isinstance(pod, dict) else None
            if not isinstance(ref, dict):
                continue
            ns, uid = ref.get('namespace'), ref.get('uid')
            if not isinstance(ns, str) or not isinstance(uid, str) or (ns, uid) not in wanted:
                continue
            space = home_space(pod, now)
            if space:
                prior = homes[ns]
                homes[ns] = tuple(map(min, prior, space)) if prior else space
            sample = network_sample(pod.get('network'), now)
            if sample:
                result[hashlib.sha256(uid.encode()).hexdigest()] = sample
    return sum(map(len, by_node.values())), result, list(homes.values())


def record(db, now, count, current, homes=()):
    db.execute('CREATE TABLE IF NOT EXISTS space (homes INTEGER, low_bytes INTEGER, low_inodes INTEGER)')
    db.execute('DELETE FROM space')
    measured = [space for space in homes if space is not None]
    db.execute('INSERT INTO space VALUES (?,?,?)', (
        len(measured), sum(b < 5 for b, _ in measured), sum(i < 5 for _, i in measured),
    ))
    # Keep the original three-column table writable by a rolled-back sampler.
    # Join coverage by time so it is never ascribed to an older writer's row.
    db.execute('CREATE TABLE IF NOT EXISTS home_coverage (at INTEGER PRIMARY KEY, expected INTEGER)')
    db.execute('DELETE FROM home_coverage')
    db.execute('INSERT INTO home_coverage VALUES (?,?)', (now, len(homes)))
    db.execute('CREATE TABLE IF NOT EXISTS last (pod TEXT PRIMARY KEY, at INTEGER, rx INTEGER, tx INTEGER)')
    db.execute('''CREATE TABLE IF NOT EXISTS totals (
        at INTEGER PRIMARY KEY, running INTEGER, sampled INTEGER, paired INTEGER,
        rx INTEGER, tx INTEGER, down REAL, up REAL)''')
    previous = {key: (at, rx, tx) for key, at, rx, tx in db.execute('SELECT * FROM last')}
    paired = rx = tx = 0
    down = up = 0.0
    for key, (stamp, r, t) in current.items():
        if key not in previous:
            continue
        start, old_r, old_t = previous[key]
        seconds = stamp - start
        if not 1 <= seconds <= 150 or r < old_r or t < old_t:
            continue
        paired += 1
        rx += r - old_r
        tx += t - old_t
        down += (r - old_r) * 8 / seconds / 1e6
        up += (t - old_t) * 8 / seconds / 1e6
    # Retain the last observation across one missed minute, never across a
    # long gap. Out-of-order kubelet snapshots cannot move the baseline back.
    db.execute('DELETE FROM last WHERE at < ? OR at > ?', (now - 150, now + 5))
    db.executemany(
        """INSERT INTO last VALUES (?,?,?,?)
           ON CONFLICT(pod) DO UPDATE SET at=excluded.at, rx=excluded.rx, tx=excluded.tx
           WHERE excluded.at > last.at""",
        ((key, *row) for key, row in current.items()),
    )
    db.execute('INSERT INTO totals VALUES (?,?,?,?,?,?,?,?)', (now, count, len(current), paired, rx, tx, down, up))
    db.execute('DELETE FROM totals WHERE at <= ?', (now - 7 * DAY,))


def list_pods():
    return query('pods', '-A', '-l', mounted.APPS, '--field-selector=status.phase=Running', '-o', 'json')['items']


def collect():
    pods = list_pods()
    now = int(time.time())

    @cache
    def stats(node):
        data = query('--raw', '/api/v1/nodes/' + node + '/proxy/stats/summary')
        return data.get('pods') if isinstance(data, dict) else None

    # Commit the network totals even if the independent disk projection fails.
    def disks():
        return mounted.collect(pods, list_pods, query, stats, now)

    return (now, *counters(pods, stats, now)), disks


def has_table(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def sample(*, check=False):
    if check:
        # Exercise the same collector and SQL without writing the live database.
        (now, count, current, homes), disks = collect()
        with closing(sqlite3.connect(':memory:')) as db:
            record(db, now, count, current, homes)
        print(f'Current counters {len(current)}/{count}, Home {sum(x is not None for x in homes)}/{len(homes)}')
        if len(current) != count or any(space is None for space in homes):
            raise RuntimeError('incomplete workspace or Home observations')
        _, expected, fresh = disks()
        disk_projection.encode(now, expected, len(fresh), fresh)
        print(f'Unique mounted disk samples {len(fresh)}/{expected}')
        if len(fresh) != expected:
            raise RuntimeError('incomplete mounted disk observations')
        return
    os.umask(0o077)
    DATABASE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if DATABASE.parent.is_symlink() or DATABASE.is_symlink() or DATABASE.parent.stat().st_mode & 0o077:
        raise ValueError('private state directory required')
    observation, disks = collect()
    with closing(sqlite3.connect(DATABASE)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        # Another run may have finished first. Never replace a newer sample.
        if has_table(db, 'totals'):
            latest = db.execute('SELECT max(at) FROM totals').fetchone()[0]
            if latest is not None and observation[0] <= latest:
                return
        record(db, *observation)
    disk_projection.save(query, CONTEXT, observation[0], *disks(), mounted.merge)


def summary(path=DATABASE, now=None):
    if now is None:
        now = int(time.time())
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        # Space, latest rates and daily totals must come from the same sample.
        db.execute('BEGIN')
        space = db.execute('SELECT * FROM space').fetchone()
        row = db.execute('SELECT * FROM totals ORDER BY at DESC LIMIT 1').fetchone()
        if row is None or space is None:
            raise ValueError('no samples')
        expected = None
        if has_table(db, 'home_coverage'):
            match = db.execute('SELECT expected FROM home_coverage WHERE at=?', (row['at'],)).fetchone()
            if match:
                expected = match[0]
        day = db.execute('''SELECT COUNT(*) AS samples, SUM(rx) AS rx_bytes, SUM(tx) AS tx_bytes,
                  COUNT(CASE WHEN running > 0 THEN 1 END) AS active_samples,
                  COUNT(CASE WHEN paired > 0 THEN 1 END) AS measured_samples,
                  MAX(down) AS peak_down_mbps, MAX(up) AS peak_up_mbps,
                  SUM(running != paired) AS partial FROM totals WHERE at > ? AND at <= ?''',
                         (now - DAY, now + 5)).fetchone()
    age = now - row['at']
    day = dict(day)
    if day['active_samples'] and not day['measured_samples']:
        for key in ('rx_bytes', 'tx_bytes', 'peak_down_mbps', 'peak_up_mbps'):
            day[key] = None
    fresh = -5 <= age <= 150
    available = fresh and (row['paired'] > 0 or row['running'] == 0)
    return dict(scope='interactive-pod-network', age_seconds=age, fresh=fresh,
                space=dict(space, expected=expected),
                running=row['running'], sampled=row['sampled'], paired=row['paired'],
                down_mbps=row['down'] if available else None, up_mbps=row['up'] if available else None,
                last_24h=day)


def report(as_json, emit=print):
    try:
        s = summary()
    except (sqlite3.Error, ValueError):
        emit('{"error":"no_samples"}' if as_json else '没有可读的采样记录，请检查 01 上的采样任务。')
        return 1
    if as_json:
        emit(json.dumps(s))
    else:
        d = s['last_24h']
        emit('交互式工作区总流量，含内网和公网，不含独立训练')
        if s['age_seconds'] < -5:
            emit('采样时间晚于当前时间，请核对 01 上的系统时钟。')
        else:
            emit(f"最近采样距今 {max(0, s['age_seconds'])} 秒，当次可比较 {s['paired']}/{s['running']} 个工作区")
        if s['fresh'] and s['running'] > s['sampled']:
            emit(f"本次有 {s['running'] - s['sampled']} 个工作区缺少计数，合计只包括已采到的工作区。")
        if s['fresh'] and s['paired']:
            emit(f"当前接收 {s['down_mbps']:.3f} Mbps，发出 {s['up_mbps']:.3f} Mbps")
        elif s['fresh'] and s['running']:
            emit('当前没有可比计数，首次采样、计数重置或缺测后需等待下一轮。')
        if d['rx_bytes'] is not None:
            emit(f"近 24 小时收到 {d['rx_bytes']/2**20:.2f} MiB，发出 {d['tx_bytes']/2**20:.2f} MiB")
            emit(f"分钟峰值接收 {d['peak_down_mbps']:.3f} Mbps，发出 {d['peak_up_mbps']:.3f} Mbps")
            emit(f"有 {d['samples']} 次记录，其中 {d['partial']} 次缺少可比样本，首次采样和计数重置不计增量")
        elif d['samples']:
            emit('近 24 小时有工作区运行，但缺少可比计数，无法计算流量和峰值。')
        else:
            emit('近 24 小时无采样记录，无法计算流量和峰值。')
        if s['age_seconds'] > 150:
            emit('采样已过期，请检查 01 上的定时任务。')
    return 0 if s['fresh'] and s['running'] == s['sampled'] else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='only verify the collector in memory')
    sample(check=parser.parse_args().check)
