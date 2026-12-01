#!/usr/bin/env python3
"""Exercise the installer only inside owned temporary directories; no sudo/systemctl."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import unittest


def private(path, text):
    path.write_text(text)
    path.chmod(0o600)


class Cases(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.root.chmod(0o755)
        self.bundle = self.root/'bundle'
        self.bundle.mkdir()
        shutil.copytree(PAYLOAD/'observer-source', self.bundle/'observer-source',
                        ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        (self.bundle/'SOURCE_REF').write_text('a'*40+'\n')
        self.inputs = self.root/'inputs'
        self.inputs.mkdir(mode=0o700)
        for name in ('registry-nfs.json','registry-longhorn.json'):
            private(self.inputs/name, json.dumps({'version':1,'users':{}}))
        private(self.inputs/'observer.env', 'LAB_STORAGE_SEND_URL=http://127.0.0.1:8100/internal/v1/storage/home/observations\nLAB_STORAGE_ORIGIN=lab-storage-observer\n')
        private(self.inputs/'policy-token','synthetic-observer-credential\n')
        private(self.inputs/'longhorn-kubeconfig','apiVersion: v1\nkind: Config\n')
        config = self.root/'executor.json'
        private(config,json.dumps({'helper':'/opt/lab-storage/releases/frozen/quota-helper',
            'device':'/dev/sda1','kubectl':'/usr/bin/kubectl',
            'storage':{'mountpoint':'/data','storage_root':'/data/lab-storage-platform'}}))
        self.executor = installer.load_executor(config)
        self.prefix = self.root/'host'

    def install(self):
        return installer.install(self.bundle,self.inputs,self.executor,self.prefix)

    def test_current_link_resolves_to_installed_code(self):
        plan = self.install()
        code = Path(plan['code'])
        current = self.prefix/'opt/lab-storage-observer/current'
        self.assertEqual(current.resolve(),code,'current link does not address the installed release')
        self.assertTrue((current/'services/lab-storage/observe_once.py').is_file())

    def test_dynamic_user_has_registry_access(self):
        self.install()
        text=(self.prefix/'etc/systemd/system/lab-storage-observer-longhorn.service').read_text()
        self.assertIn('DynamicUser=yes',text)
        argument=text.split('--registry ',1)[1].split()[0].strip('"\'')
        credentials={}
        for line in text.splitlines():
            if line.startswith('LoadCredential='):
                key, _, path=line.removeprefix('LoadCredential=').partition(':')
                credentials[key]=path
        via_credentials=any(path.endswith('/registry-longhorn.json') and
            (('$CREDENTIALS_DIRECTORY/'+key) in argument or ('%d/'+key) in argument)
            for key,path in credentials.items())
        direct=Path(argument)
        readable=direct.is_file() and bool(direct.stat().st_mode & 0o004)
        if readable:
            readable=all(p.stat().st_mode & 0o001 for p in (direct.parent,*direct.parents) if p.is_relative_to(self.prefix))
        self.assertTrue(via_credentials or readable,'DynamicUser cannot read root-private registry passed as a direct path')

    def test_installed_public_code_is_traversable_for_dynamic_user(self):
        code=Path(self.install()['code'])
        blocked=[]
        for p in [code,*code.rglob('*')]:
            needed=0o001 if p.is_dir() else 0o004
            if not p.is_symlink() and not p.stat().st_mode & needed:
                blocked.append(str(p.relative_to(code)))
        self.assertFalse(blocked,'installed code retains private source permissions: '+str(blocked[:5]))

    def test_failed_update_keeps_previous_current(self):
        self.install()
        current=self.prefix/'opt/lab-storage-observer/current'
        old=os.readlink(current)
        (self.bundle/'SOURCE_REF').write_text('b'*40+'\n')
        private(self.inputs/'policy-token','different-synthetic-credential\n')
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(os.readlink(current),old,'refused config update switched current before validation')

    def test_units_can_be_enabled_at_boot(self):
        self.install()
        for p in (self.prefix/'etc/systemd/system').glob('lab-storage-observer-*.service'):
            text=p.read_text()
            self.assertRegex(text,r'(?ms)^\[Install\].*^WantedBy=.+','unit has no boot enablement target: '+p.name)

    def test_missing_import_module_refused_before_install(self):
        (self.bundle/'observer-source/services/lab-storage/lab_storage/observe.py').unlink()
        with self.assertRaises(ValueError):
            installer.plan(self.bundle,self.inputs,self.executor,self.prefix)
        self.assertFalse(self.prefix.exists())


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--payload',type=Path,required=True)
    args=parser.parse_args()
    PAYLOAD=args.payload.resolve(strict=True)
    spec=importlib.util.spec_from_file_location('r30h_installer',args.source/'deploy/coder-candidate/storage-r30/install_observer.py')
    installer=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    unittest.main(argv=[__file__],verbosity=2)
