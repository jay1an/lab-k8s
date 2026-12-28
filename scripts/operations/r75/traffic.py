"""One-minute interactive workspace network rates, measured at the Pod interface."""
from contextlib import closing
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import time

DATABASE = Path.home() / '.local/state/lab-workspace-traffic/rates.sqlite3'
CONTEXT = 'kubernetes-admin@lab-gpu-cloud'
SELECTOR = 'app=coder-workspace,lab.example/managed-by=lab-runtime,lab.example/workspace-id'
DAY = 86400


def query(*args):
    cmd = ['/usr/bin/kubectl', '--context', CONTEXT, '--request-timeout=7s', 'get', *args]
    return json.loads(subprocess.check_output(cmd, timeout=12, stderr=subprocess.DEVNULL))


def home_space(pod, now):
    """Return free percentages for this owner's Home only. Kubelet may omit new mounts."""
    ns = pod['podRef']['namespace']
    name = 'home-' + ns.removeprefix('coder-u-').replace('-', '')
    for volume in pod.get('volume', []):
        ref = volume.get('pvcRef') or {}
        if (volume.get('name') != 'home' or ref.get('name') != name or ref.get('namespace') != ns
                or not volume.get('time') or not volume.get('inodes') or not volume.get('capacityBytes')
                or volume.get('availableBytes') is None or volume.get('inodesFree') is None):
            continue
        stamp = datetime.fromisoformat(volume['time'].replace('Z', '+00:00')).timestamp()
        if -5 <= now - stamp <= 180:
            return (100 * volume['availableBytes'] / volume['capacityBytes'],
                    100 * volume['inodesFree'] / volume['inodes'])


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

    result, homes = {}, {}
    for node, wanted in by_node.items():
        if not node.startswith('lab-t4-') or not node.removeprefix('lab-t4-').isdigit():
            raise ValueError('unexpected workspace node')
        for pod in read_stats(node):
            ref = pod['podRef']
            if (ref['namespace'], ref['uid']) not in wanted:
                continue
            space = home_space(pod, now)
            if space:
                homes[ref['namespace']] = space
            net = pod.get('network') or {}
            if not net.get('time'):
                continue
            stamp = int(datetime.fromisoformat(net['time'].replace('Z', '+00:00')).timestamp())
            if -5 <= now - stamp <= 90 and net.get('rxBytes', -1) >= 0 and net.get('txBytes', -1) >= 0:
                key = hashlib.sha256(ref['uid'].encode()).hexdigest()
                result[key] = (stamp, net['rxBytes'], net['txBytes'])
    return sum(map(len, by_node.values())), result, list(homes.values())


def record(db, now, count, current, homes=()):
    db.execute('CREATE TABLE IF NOT EXISTS space (homes INTEGER, low_bytes INTEGER, low_inodes INTEGER)')
    db.execute('DELETE FROM space')
    db.execute('INSERT INTO space VALUES (?,?,?)', (len(homes), sum(b < 5 for b, _ in homes),
                                                        sum(i < 5 for _, i in homes)))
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
    db.execute('DELETE FROM last')
    db.executemany('INSERT INTO last VALUES (?,?,?,?)', ((key, *row) for key, row in current.items()))
    db.execute('INSERT INTO totals VALUES (?,?,?,?,?,?,?,?)', (now, count, len(current), paired, rx, tx, down, up))
    db.execute('DELETE FROM totals WHERE at <= ?', (now - 7 * DAY,))


def sample():
    os.umask(0o077)
    DATABASE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if DATABASE.parent.is_symlink() or DATABASE.is_symlink() or DATABASE.parent.stat().st_mode & 0o077:
        raise ValueError('private state directory required')
    with sqlite3.connect(DATABASE) as db:
        db.execute('BEGIN IMMEDIATE')
        pods = query('pods', '-A', '-l', SELECTOR, '--field-selector=status.phase=Running', '-o', 'json')
        now = int(time.time())
        def stats(node):
            return query('--raw', '/api/v1/nodes/' + node + '/proxy/stats/summary')['pods']
        count, current, homes = counters(pods['items'], stats, now)
        record(db, now, count, current, homes)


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
        day = db.execute('''SELECT COUNT(*) AS samples, SUM(rx) AS rx_bytes, SUM(tx) AS tx_bytes,
                  MAX(down) AS peak_down_mbps, MAX(up) AS peak_up_mbps,
                  SUM(running != paired) AS partial FROM totals WHERE at > ? AND at <= ?''',
                         (now - DAY, now + 5)).fetchone()
    age = now - row['at']
    return dict(scope='interactive-pod-network', age_seconds=age, fresh=-5 <= age <= 150, space=dict(space),
                running=row['running'], sampled=row['sampled'], paired=row['paired'],
                down_mbps=row['down'], up_mbps=row['up'], last_24h=dict(day))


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
        if s['fresh'] and s['paired']:
            emit(f"当前接收 {s['down_mbps']:.3f} Mbps，发出 {s['up_mbps']:.3f} Mbps")
        if d['samples']:
            emit(f"近 24 小时收到 {d['rx_bytes']/2**20:.2f} MiB，发出 {d['tx_bytes']/2**20:.2f} MiB")
            emit(f"分钟峰值接收 {d['peak_down_mbps']:.3f} Mbps，发出 {d['peak_up_mbps']:.3f} Mbps")
            emit(f"有 {d['samples']} 次记录，其中 {d['partial']} 次缺少可比样本，首次采样和计数重置不计增量")
        else:
            emit('近 24 小时无采样记录，无法计算流量和峰值。')
        if s['age_seconds'] > 150:
            emit('采样已过期，请检查 01 上的定时任务。')
    return 0 if s['fresh'] and s['running'] == s['sampled'] else 1


if __name__ == '__main__':
    sample()
