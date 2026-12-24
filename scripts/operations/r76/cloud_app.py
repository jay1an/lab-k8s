"""Stage a reviewed Nextcloud app tree, then switch atomically with rollback."""
import argparse
import base64
from dataclasses import dataclass
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

OPS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(OPS / 'r59'))
import cloud
from cloud import require

LOCK = cloud.root / 'target/r71/cloud.lock'


@dataclass(frozen=True)
class Change:
    app: str
    path: str
    before: str
    after: str
    names: frozenset[str]


CHANGES = {
    'views': Change('lab_exchange_dav', 'deploy/coder-candidate/r50/cloud/nextcloud/apps/lab_exchange_dav',
                    '222dc4f2c5e7348ee4b3ff58e30d6a6d88cb50f2', '7e2af1908f490abdd9de52a22769c07cd7b3d78d',
                    frozenset('lib/' + f + '.php' for f in (
                        'AppInfo/Application', 'Mount/PersonalMount', 'Mount/PersonalProvider',
                        'Scope/ScopeStore', 'Storage/ExchangeDAV', 'Storage/PersonalDAV'))),
}


def plan(change):
    before = cloud.tree(change.before, change.path)
    after = cloud.tree(change.after, change.path)
    updates = {p: base64.b64encode(body).decode('ascii') for p, body in after.items() if before.get(p) != body}
    require(before.keys() <= after.keys() and updates.keys() == change.names, 'unexpected app source change')
    return json.dumps({change.app: [cloud.digests(before), cloud.digests(after), updates]}).encode()


def php(source, *args):
    result = subprocess.run(cloud.app + ['php', '-r', source, *args], capture_output=True, text=True, timeout=35)
    if result.returncode:
        for line in (result.stderr + result.stdout).splitlines():
            if 'Fatal error:' in line or 'Parse error:' in line or 'Uncaught ' in line:
                print(line.split(' in /var/www')[0][:220])
                break
    require(result.returncode == 0, 'Cloud compatibility check ' + str(result.returncode))
    return result.stdout.strip()


def check_views(change, stage):
    path = 'custom_apps/' + ('.r59-' + change.after[:12] + '/' if stage else '') + change.app
    code = r'''
        require 'lib/base.php';
        if ($argv[2]==='live') \OC_App::loadApps();
        $path = $argv[1].'/lib/';
        foreach (['Scope/ScopeStore','Storage/ExchangeDAV','Storage/PersonalDAV',
                  'Mount/PersonalMount','Mount/PersonalProvider'] as $file) {
            $class = 'OCA\\LabExchangeDav\\'.str_replace('/','\\',$file);
            if (!class_exists($class, false)) require_once $path.$file.'.php';
            $loaded = (new ReflectionClass($class))->getFileName();
            if (realpath($loaded)!==realpath($path.$file.'.php')) exit(20);
        }
        $mounts = \OCP\Server::get(\OCP\Files\Config\IMountProviderCollection::class);
        $provider = \OCA\LabExchangeDav\Mount\PersonalProvider::class;
        if ($argv[2]==='live' && !in_array($provider,array_map('get_class',$mounts->getProviders()),true)) exit(21);
        $adapter = (new ReflectionClass(\OCA\LabExchangeDav\Storage\PersonalDAV::class))->newInstanceWithoutConstructor();
        if ($adapter->needsPartFile() || $adapter->touch('example.py')!==false) exit(22);
        echo "OK";
    '''
    require(php(code, path, 'stage' if stage else 'live') == 'OK', 'provider check')
    print('PASS DAV classes and upload contract', 'staged' if stage else 'registered')


def no_grants():
    require(php(r'''
        require 'lib/base.php';
        $c=\OCP\Server::get(\OCP\IConfig::class);
        foreach ($c->getAppKeys('lab_exchange_dav') as $key) {
            if (str_starts_with($key,'views-')) exit(23);
        }
        echo "OFF";
    ''') == 'OFF', 'disable all personal views before restoring the provider')


def run(key, mode):
    change = CHANGES[key]
    pod = cloud.current()
    payload = plan(change)

    def apply(phase):
        require(cloud.current() == pod, 'Cloud changed')
        subprocess.run(cloud.app + ['python3', '-IB', '-c', cloud.operation, phase, change.after[:12]],
                       input=payload, check=True, timeout=50)

    if key == 'views' and mode in ('restore', 'switch'):
        no_grants()
    if mode in ('stage', 'switch'):
        apply('stage')
        if key == 'views':
            check_views(change, True)
    if mode == 'stage':
        return
    apply(mode)
    try:
        if mode == 'switch':
            apply('verify')
        if key == 'views' and mode in ('switch', 'verify'):
            check_views(change, False)
        require(cloud.current() == pod, 'Cloud changed after release')
    except BaseException:
        if mode == 'switch':
            apply('restore')
            print('Restored prior app')
        raise


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', choices=CHANGES)
    parser.add_argument('mode', choices=('inspect', 'stage', 'switch', 'verify', 'restore'))
    args = parser.parse_args()
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(args.app, args.mode)
