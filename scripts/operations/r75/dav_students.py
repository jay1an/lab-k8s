"""Change one existing student DAV CPU ceiling after an idle window. No file writes."""
import argparse
import copy
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time

OPS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(OPS / 'r74'))
import dav_burst as dav
from dav_burst import require
import exchange_students

STUDENTS = {'r22a': '0a985f29-705f-46bb-bf6d-caf0e8915d62',
            'r22b': 'ad3c6499-6743-4726-b209-836922715c87'}

# Cloud is the DAV client. Inspect connection counts only, including mapped IPv4.
CONNECTIONS = r"""
$targets = [];
foreach (json_decode(stream_get_contents(STDIN), true) as $ip) {
    $address = strtoupper(bin2hex(strrev(inet_pton($ip)))) . ':20FB';
    $targets[] = $address;
    $targets[] = '0000000000000000FFFF0000' . $address;
}
$count = 0;
foreach (['tcp','tcp6'] as $family) {
    $rows = file('/proc/net/'.$family);
    if (!$rows) exit(2);
    foreach (array_slice($rows,1) as $line) {
        $fields = preg_split('/\s+/',trim($line));
        if (in_array($fields[2],$targets,true) && $fields[3] !== '06') $count++;
    }
}
echo $count;
"""


def ready(vol, limit):
    pod, = vol.get('pods', '-n', vol.ns, '-l', 'app=lab-exchange-dav')['items']
    container, = pod['spec']['containers']
    require(not pod['metadata'].get('deletionTimestamp') and container['image'] == dav.IMAGE
            and pod['metadata']['labels']['lab.example/storage-id'] == vol.sid
            and container['resources']['limits']['cpu'] == limit
            and pod['status']['containerStatuses'][0]['ready'], 'unexpected DAV pod')
    return pod


def idle_guard(vol, name, limit):
    pod = ready(vol, limit)
    service = vol.get('svc', name, '-n', vol.ns)
    require([p['port'] for p in service['spec']['ports']] == [8443], 'unexpected DAV port')
    endpoints = [service['spec']['clusterIP'], pod['status']['podIP']]

    def idle():
        count = vol.k('-n', 'lab-cloud', 'exec', '-i', 'cloud-0', '-c', 'app', '--', 'php',
                      '-r', CONNECTIONS, obj=endpoints)
        require(count == '0', 'Cloud has DAV connections, try later')

    for _ in range(10):
        idle()
        time.sleep(2)
    require(ready(vol, limit)['metadata']['uid'] == pod['metadata']['uid'], 'DAV changed')
    idle()
    print('PASS 20s without active Cloud connections to this DAV')
    return idle


def run(username, action):
    owner = STUDENTS[username]
    require(exchange_students.select(username) == 'coder-u-' + owner, 'student changed')
    import exchange_volume as vol
    import exchange_dav_live as live
    # The controller checker loads the QA binding at import time. Keep it isolated.
    subprocess.run([sys.executable, '-IB', dav.__file__, 'controller'], check=True, timeout=60)
    name = 'exchange-dav-' + vol.sid
    identity, original, previous = dav.check(vol, name, owner)
    require(previous in ('1', '250m'), 'unexpected ceiling')
    ready(vol, previous)
    live.probe()
    print(username, 'DAV limit', previous)
    target = {'check': previous, 'apply': '1', 'restore': '250m'}[action]
    if previous == target:
        return
    idle = idle_guard(vol, name, previous)
    try:
        dav.change(vol, name, identity, original, previous, target, owner=owner, before_write=idle)
        ready(vol, target)
        live.probe()
        print('PASS', username, 'DAV limit', target, 'same volume, no workspace changes')
    except BaseException:
        expected = copy.deepcopy(original)
        expected['template']['spec']['containers'][0]['resources']['limits']['cpu'] = target
        if dav.check(vol, name, owner) == (identity, expected, target):
            dav.change(vol, name, identity, expected, target, previous, owner=owner, before_write=idle)
            print('Reverted', username, 'DAV CPU limit')
        raise


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'apply', 'restore'])
    parser.add_argument('student', choices=STUDENTS)
    args = parser.parse_args()
    with (dav.ROOT / 'target/r71/backend.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_NB | fcntl.LOCK_EX)
        run(args.student, args.action)
