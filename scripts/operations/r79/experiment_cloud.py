"""Nextcloud commands for the bound experiment mount. No student session required."""

import time

from student_cloud import CONFIG_PROPAGATION, php, view
from student_control import OPS, check
from experiment_dav import Backend

import nextcloud_external as external


def occ(args):
    code = """$_SERVER["argv"]=$argv=array_merge(["occ"],json_decode(stream_get_contents(STDIN),true));
        $_SERVER["argc"]=$argc=count($argv);require "console.php";"""
    result = php(code, args)
    if result.returncode:
        raise external.OccError('Nextcloud CLI ' + args[0] + ' failed')
    result.stdout = result.stdout.decode()
    return result


def has_mount(disk):
    return external.has_mount(occ, disk.cloud_user)


def unpublished(disk):
    return (
        not has_mount(disk)
        and not external.has_scope(occ, disk.cloud_user)
        and certificate(disk) not in occ(['security:certificates']).stdout
    )


def check_mount(backend):
    info = external.verify_mount(occ, backend.state)
    check(
        info['mode'] == 'active' and info['user'] == backend.disk.cloud_user and info['mount_present'],
        'mount',
    )
    return info


def set_views(backend, enabled):
    info = check_mount(backend)

    def command(action):
        return view([action, info['user'], info['mount_id'], backend.disk.sid])

    if enabled:
        if command('enable') == 'enabled':
            time.sleep(CONFIG_PROPAGATION)
        check(command('refresh') == 'active', 'mount', retry=True)
    else:
        check(command('off') == 'off', 'mount')
        time.sleep(CONFIG_PROPAGATION)


def certificate(disk):
    return 'exchange-' + disk.sid + '.crt'


def remove_ca(disk):
    name = certificate(disk)
    if name in occ(['security:certificates']).stdout:
        occ(['security:certificates:remove', name])
        check(name not in occ(['security:certificates']).stdout, 'mount', retry=True)


def enable(backend: Backend, projects):
    name = certificate(backend.disk)
    if name not in occ(['security:certificates']).stdout:
        code = (OPS / 'dav_install_ca.php').read_text().removeprefix('<?php')
        result = php(code, [name, (backend.tls / 'ca.pem').read_text()])
        check(result.returncode == 0, 'mount', retry=True)
    check(name in occ(['security:certificates']).stdout, 'mount', retry=True)
    if not has_mount(backend.disk):
        external.ensure_scope(occ, backend.state)
        time.sleep(CONFIG_PROPAGATION)
        external.apply_mount(occ, backend.state)
        time.sleep(CONFIG_PROPAGATION)
    set_views(backend, projects)


def close(backend: Backend):
    if has_mount(backend.disk):
        set_views(backend, False)
        external.remove_mount(occ, backend.state)
        time.sleep(CONFIG_PROPAGATION)
    external.close_scope(occ, backend.state)
