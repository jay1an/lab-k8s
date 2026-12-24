"""Enable or withdraw the two Nextcloud views for one existing DAV grant."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import personal_dav as backend
from personal_dav import require

FOLDERS = ('我的项目', '训练结果')
# The PHP web workers cache NC34 AppConfig in APCu for up to 3 seconds.
# An immediate web request could re-register the old mount set.
CONFIG_PROPAGATION = 4

# No file contents or directory listings. Test the two exact names only,
# and never replace a student's existing local folder or incoming share.
CONTROL = r'''
require 'lib/base.php';
\OC_App::loadApps();
[$action,$uid,$id,$sid] = json_decode(stream_get_contents(STDIN),true);
$user = \OCP\Server::get(\OCP\IUserManager::class)->get($uid);
$config = \OCP\Server::get(\OCP\IConfig::class);
$collection = \OCP\Server::get(\OCP\Files\Config\IMountProviderCollection::class);
$provider = \OCA\LabExchangeDav\Mount\PersonalProvider::class;
if (!in_array($provider, array_map('get_class', $collection->getProviders()), true)) exit(11);
if (!$user || $user->getUID()!==$uid || !$user->isEnabled()) exit(12);
$key = 'views-'.$sid;
$app = 'lab_exchange_dav';
$current = $config->getAppValue($app,$key,'');
if ($current!=='' && $current!==$id) exit(13);
if ($action==='off') {
    $config->deleteAppValue($app,$key);
    $collection->getMountCache()->registerMounts($user,[],[$provider]);
    echo "off";
    exit;
}
if ($current==='') {
    $folder=\OCP\Server::get(\OCP\Files\IRootFolder::class)->getUserFolder($uid);
    foreach ($provider::FOLDERS as $label) {
        if ($folder->nodeExists($label)) exit(14);
    }
    if ($action==='enable') {
        $config->setAppValue($app,$key,$id);
        echo "enabled";
    } else {
        echo "off";
    }
    exit;
}
$mounts=$collection->getUserMountsForProviderClasses($user,[$provider]);
if (count($mounts)!==2) exit(15);
$expected = ['我的项目'=>7,'训练结果'=>1];
$ids=[];
foreach ($mounts as $mount) {
    $name = basename($mount->getMountPoint());
    $storage = $mount->getStorage();
    if (!isset($expected[$name]) || $mount->getMountPoint()!=='/'.$uid.'/files/'.$name.'/' ||
        $mount->getMountProvider()!==$provider || $mount->getOption('enable_sharing',true)!==false ||
        !$storage || !$storage->file_exists('') || !$storage->is_dir('')) exit(16);
    if ($storage->getPermissions('')!==$expected[$name] || $storage->isSharable('')) exit(17);
    // The mount cache skips providers whose storage root has no ID yet.
    // Register only the two roots, never walk an owner's project tree.
    if ($action==='refresh' && $mount->getStorageRootId()<1) {
        $storage->getScanner()->scanFile('');
    }
    if ($mount->getStorageRootId()<1) exit(19);
    $ids[]=$storage->getId();
    unset($expected[$name]);
}
if ($expected || count(array_unique($ids))!==2) exit(18);
if ($action==='refresh') $collection->getMountCache()->registerMounts($user,$mounts,[$provider]);
echo "active";
'''

REASONS = {11: 'provider inactive', 12: 'user unavailable', 13: 'different mount ID',
           14: 'folder already in use, no changes', 15: 'grant or provider mismatch',
           16: 'storage or path check', 17: 'permissions check', 18: 'duplicate view', 19: 'unscanned root'}


def visible(cloud, enabled):
    def inspect(session, profile):
        require(profile['id'] == cloud.b['nc_uid'] and set(profile['groups']) == {cloud.web['student']},
                'unexpected login')
        session.headers['requesttoken'] = session.get(cloud.web['nc'] + '/csrftoken', timeout=20).json()['token']
        for index, name in enumerate(FOLDERS):
            status, permissions = cloud.web['props'](session, profile['id'], name)
            print(name, 'HTTP', status, 'permissions', permissions)
            if enabled:
                require(status == 207 and permissions and 'S' not in permissions
                        and 'D' not in permissions and ('C' in permissions) == (index == 0)
                        and (index == 0 or not set('WKNV').intersection(permissions)),
                        'unexpected DAV permissions')
            else:
                require(status == 404, 'view still present')
        return True

    require(cloud.nc['login'](cloud.a, 1, cloud.web['nc'] + '/apps/user_oidc/code', inspect) is not None,
            'login failed')


def run(username, action):
    vol = backend.select(username)
    import exchange_cloud_live as cloud
    info = cloud.external.verify_mount(cloud.occ, cloud.state)
    require(info['mode'] == 'active' and info['user'] == vol.b['nc_uid'] and info['mount_present'],
            'missing owner grant')

    def control(task):
        result = cloud.php(CONTROL, [task, info['user'], info['mount_id'], vol.sid])
        if result.returncode:
            reason = REASONS.get(result.returncode, 'CLI failure ' + str(result.returncode))
            raise RuntimeError(task + ' ' + reason)
        state = result.stdout.strip()
        require(state in ('off', 'enabled', 'active'), 'invalid state')
        return state

    if action == 'disable':
        require(control('off') == 'off', 'could not withdraw')
        time.sleep(CONFIG_PROPAGATION)
        require(control('check') == 'off', 'mount withdrawal incomplete')
        visible(cloud, False)
        return
    owner = backend.ACCOUNTS[username]
    backend.controller(vol)
    binding = backend.home(vol, owner)
    identity, spec, limit = backend.dav.check(vol, 'exchange-dav-' + vol.sid, owner)
    backend.dav_students.ready(vol, limit)
    initial = control('check')
    print('PASS parent grant and name checks', username, initial)
    if initial == 'off' and action == 'check' and 'initContainers' not in spec['template']['spec']:
        print('Legacy DAV still active. No changes.')
        return
    backend.prior(spec, binding)
    if action == 'check':
        return
    changed = initial == 'off' and action == 'enable'
    try:
        if changed:
            require(control('enable') == 'enabled', 'concurrent grant change')
            time.sleep(CONFIG_PROPAGATION)
        require(control('refresh' if changed else 'verify') == 'active', 'views are not active')
        visible(cloud, True)
        require(backend.dav.check(vol, 'exchange-dav-' + vol.sid, owner) == (identity, spec, limit)
                and backend.home(vol, owner) == binding, 'concurrent storage change')
    except BaseException:
        if changed:
            control('off')
            time.sleep(CONFIG_PROPAGATION)
            visible(cloud, False)
            print('Withdrew new Cloud views. Parent mount unchanged.')
        raise
    print('PASS', username, 'two owner-only personal disk views')


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('username', choices=backend.ACCOUNTS)
    parser.add_argument('action', choices=('enable', 'verify', 'check', 'disable'))
    args = parser.parse_args()
    backend.LOCK.parent.mkdir(exist_ok=True, parents=True)
    with backend.LOCK.open('a') as lock, (backend.LOCK.parent / 'cloud.lock').open('a') as cloud_lock:
        for item in (lock, cloud_lock):
            fcntl.flock(item, fcntl.LOCK_NB | fcntl.LOCK_EX)
        run(args.username, args.action)
