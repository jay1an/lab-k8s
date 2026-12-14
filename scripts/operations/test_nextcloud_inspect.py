import importlib.util
import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('inventory', Path(__file__).with_name('nextcloud-inspect.py'))
inventory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inventory)


class InspectTest(unittest.TestCase):
    rows = [
        dict(ID='web', Names='ra-web', Image='nginx:1.27-alpine',
             Ports='0.0.0.0:80->80/tcp, 0.0.0.0:8080->80/tcp, [::]:8080->80/tcp'),
        dict(ID='app', Names='ra-app', Image='nextcloud:34', Ports='80/tcp'),
        dict(ID='cron', Names='ra-cron', Image='nextcloud:34', Ports='8080/tcp'),
        dict(ID='other', Names='other', Image='nextcloud:34', Ports='0.0.0.0:18080->80/tcp'),
    ]

    def fake(self, *args):
        if args[0] == 'inspect':
            cid = args[-1]
            net = 'other' if cid == 'other' else 'archive'
            return json.dumps({net: {'Aliases': ['nc' if cid in ('app', 'other') else cid]}})
        if args[:3] == ('exec', 'web', 'nginx'):
            return self.conf
        if args[0] == 'exec' and args[2] == 'sh':
            self.probed.append(args[1])
            if not self.php:
                raise subprocess.CalledProcessError(1, args)
            return ''
        self.fail(args)

    def setUp(self):
        self.conf = 'upstream pool { server nc:80; } location / { proxy_pass http://pool; }'
        self.probed = []
        self.php = True

    def test_proxy(self):
        self.assertEqual(inventory.select(self.rows), ['web'])
        with patch.object(inventory, 'docker', self.fake):
            self.assertEqual(inventory.resolve(self.rows, 'web'), 'app')
        self.assertEqual(self.probed, ['app'])

    def test_missing_or_multiple(self):
        with patch.object(inventory, 'docker', self.fake):
            self.php = False
            with self.assertRaises(SystemExit):
                inventory.resolve(self.rows, 'web')
            self.php = True
            self.conf = 'fastcgi_pass nc:9000; proxy_pass http://cron:80;'
            with self.assertRaises(SystemExit):
                inventory.resolve(self.rows, 'web')


if __name__ == '__main__':
    unittest.main()
