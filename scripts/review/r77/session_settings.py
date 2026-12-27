"""Exercise the exact session config installer only inside a throwaway Nextcloud directory."""

import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from cloud_sessions import HOST, PATH
from cloud_sessions.application import FILE, setting_args


def check(php, env):
    with TemporaryDirectory(dir=env.get('TMPDIR')) as tmp:
        root = Path(tmp).resolve()
        directory = root / 'config'
        directory.mkdir()
        target = directory / FILE.name

        def run(*args, fail=False):
            result = subprocess.run([*php, *args], cwd=root, env=env, capture_output=True, text=True)
            if (result.returncode == 0) == fail:
                raise RuntimeError('session config operation failed or unexpected file accepted')
            return result.stdout.strip()

        def command(mode, **kwargs):
            return run(*setting_args(mode, str(root), os.geteuid()), **kwargs)

        assert command('inspect') == 'absent'
        assert command('install') == command('install') == command('inspect') == 'installed'
        assert target.read_bytes() == FILE.read_bytes()
        assert target.stat().st_mode & 0o777 == 0o600
        evaluate = """
        $_SERVER['HTTP_HOST']=$argv[1];
        $_SERVER['REQUEST_METHOD']=$argv[2];
        $_SERVER['REQUEST_URI']=$argv[3];
        require $argv[4];
        // Nextcloud loads the regular proxy exclusions from another file.
        // Keep numeric keys whichever of the two settings is included first.
        $domains = ['trusted_domains' => ['localhost', 'cloud.lab.apple1ab.site']];
        $dav = ['proxyexclude' => ['disk.local', 'files.local']];
        $merged = array_replace_recursive($domains, $CONFIG, $dav);
        if ($merged != array_replace_recursive($domains, $dav, $CONFIG)) {
            exit(4);
        }
        echo json_encode($merged);
        """
        for host, method, path in [
            (HOST, 'GET', PATH),
            (HOST, 'POST', '/login'),
            (HOST, 'POST', PATH + '?query'),
            (HOST, 'POST', PATH + '/'),
            ('cloud.lab.apple1ab.site', 'POST', PATH),
            (HOST, 'POST', PATH),
        ]:
            result = json.loads(run('-r', evaluate, '--', host, method, path, str(target)))
            if (host, method, path) == (HOST, 'POST', PATH):
                assert result == dict(
                    trusted_domains={'0': 'localhost', '1': 'cloud.lab.apple1ab.site', 'lab-logout': HOST},
                    allow_local_remote_servers=True,
                    proxyexclude={
                        '0': 'disk.local',
                        '1': 'files.local',
                        'lab-logout': 'idp.lab.apple1ab.site',
                    },
                )
            else:
                assert result == dict(
                    trusted_domains=['localhost', 'cloud.lab.apple1ab.site'],
                    proxyexclude=['disk.local', 'files.local'],
                )
        target.write_text('local edit')
        command('remove', fail=True)
        command('install', fail=True)
        assert target.read_text() == 'local edit'
        target.unlink()
        target.symlink_to(FILE)
        command('remove', fail=True)
        assert target.is_symlink()
        target.unlink()
        assert command('install') == 'installed'
        assert command('remove') == command('remove') == 'absent'
        assert not any(directory.iterdir())
        print('PASS scoped Cloud route, atomic installation, drift and clean rollback')
