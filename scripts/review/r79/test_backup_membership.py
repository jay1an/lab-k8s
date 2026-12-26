"""Longhorn group membership reuses an existing schedule and immutable PVC receipts."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import experiment_backup as backup


class ExperimentBackup(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        sid = uuid4().hex
        owner = str(uuid4())
        uid = str(uuid4())
        self.name = 'pvc-' + uid
        ns = 'coder-u-' + owner
        claim = 'exchange-' + sid
        self.anchor = dict(
            binding=dict(coder_uuid=owner, storage_id=sid, generation=1),
            namespace=ns,
            claim=claim,
            pvc_uid=uid,
            volume_handle=self.name,
        )
        self.volume = dict(
            metadata=dict(labels={}, name=self.name, resourceVersion='1'),
            spec=dict(size=str(10 << 30), backupTargetName='nas-main'),
            status=dict(
                robustness='healthy', kubernetesStatus=dict(namespace=ns, pvcName=claim, pvName=self.name)
            ),
        )
        self.job = dict(metadata=dict(name=backup.JOB), spec=deepcopy(backup.SPEC))
        self.inventory = {
            ('pv', self.name): dict(
                spec=dict(
                    claimRef=dict(uid=uid, namespace=ns, name=claim),
                    csi=dict(driver='driver.longhorn.io', volumeHandle=self.name),
                    storageClassName='lab-exchange-longhorn',
                    persistentVolumeReclaimPolicy='Retain',
                )
            ),
            ('backuptargets.longhorn.io', 'nas-main'): dict(
                status=dict(available=True),
                spec=dict(backupTargetURL='nfs://192.168.1.201:/nas/longhorn-backup'),
            ),
            (backup.VOL,): dict(items=[self.volume]),
            (backup.VOL, self.name): self.volume,
            (backup.RJ,): dict(items=[self.job]),
            ('cronjob', backup.JOB): dict(spec=dict(schedule=backup.SPEC['cron'])),
        }
        self.writes = []

    def command(self, *args):
        self.assertEqual(
            args, ('label', backup.VOL, self.name, backup.LABEL + '=enabled', '--resource-version=1')
        )
        self.writes.append(args)
        self.volume['metadata']['labels'][backup.LABEL] = 'enabled'

    def apply(self):
        with (
            patch.object(backup, 'get', lambda *args: deepcopy(self.inventory[args])),
            patch.object(backup, 'k', self.command),
            patch.object(backup.time, 'sleep'),
        ):
            return backup.policy(self.anchor, True, receipts=self.home)

    def test_legacy_and_new_receipts_match_only_this_device(self):
        receipts = [
            self.home / 'r50-example',
            self.home / 'r79-operator/volumes' / self.anchor['binding']['storage_id'] / '1',
        ]
        for root in receipts:
            root.mkdir(parents=True)
            path = root / 'volume.json'
            path.write_text(json.dumps(self.anchor))
            self.assertEqual(backup.members(self.home, {self.name: self.volume}), {self.name})
            path.write_text(json.dumps(dict(self.anchor, namespace='another')))
            with self.assertRaisesRegex(RuntimeError, 'mismatch'):
                backup.members(self.home, {self.name: self.volume})
            path.unlink()

    def test_no_new_schedule_or_unexpected_member(self):
        self.inventory[backup.RJ,]['items'].clear()
        with self.assertRaisesRegex(RuntimeError, 'missing'):
            self.apply()
        self.inventory[backup.RJ,]['items'].append(self.job)
        self.inventory[backup.VOL,]['items'].append(
            dict(metadata=dict(name='other', labels={backup.LABEL: 'enabled'}))
        )
        with self.assertRaisesRegex(RuntimeError, 'foreign'):
            self.apply()
        self.assertFalse(self.writes)

    def test_attached_once_and_schedule_checked_before_write(self):
        self.job['spec']['retain'] = 99
        with self.assertRaisesRegex(RuntimeError, 'drift'):
            self.apply()
        self.assertFalse(self.writes)
        self.job['spec'] = deepcopy(backup.SPEC)
        self.assertEqual(set(self.apply()), {self.name})
        self.apply()
        self.assertEqual(len(self.writes), 1)
