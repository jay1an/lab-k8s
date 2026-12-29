"""Exercise old CPU/GPU build entry points in a temporary copy without the host store."""

import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

REVIEW = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REVIEW))
from local import oci_input, oci_output as output

BUILD = REVIEW.parents[1] / 'deploy/workspace-images'


def example_archive(path, *, repeated=False, bad=None):
    """A tiny, single-base layout. No pull, cache, network or actual image needed."""
    with tarfile.open(path, 'w') as tar:
        def add(name, content):
            item = tarfile.TarInfo(name)
            item.size = len(content)
            tar.addfile(item, io.BytesIO(content))

        def blob(content):
            digest = hashlib.sha256(content).hexdigest()
            add('blobs/sha256/' + digest, content)
            return {'digest': 'sha256:' + digest, 'size': len(content)}

        add('oci-layout', b'{"imageLayoutVersion":"1.0.0"}')
        cfg = blob(b'{"os":"linux","architecture":"amd64"}')
        layer = blob(b'payload')
        if repeated:
            blob(b'payload')
        manifest = blob(json.dumps({'config': cfg, 'layers': [layer]}).encode())
        manifest['annotations'] = {'org.opencontainers.image.ref.name': 'old'}
        add('index.json', json.dumps({'schemaVersion': 2, 'manifests': [manifest]}).encode())
        if bad:
            bad(tar, add, layer['digest'][7:])
    return cfg['digest'], manifest['digest'][7:]


class ImagePlacement(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.disk = self.root / 'disk'
        self.cache = self.disk / 'offline-builds'
        self.cache.mkdir(parents=True)
        self.target = self.root / 'target'
        self.enterContext(patch.object(output.socket, 'gethostname', return_value='lab-control-01'))
        self.enterContext(patch.object(output.scratch, 'data_disk_available', return_value=True))
        disk = output.archive_disk
        self.enterContext(patch.multiple(disk, ROOT=self.cache, DISK=self.disk))
        self.enterContext(patch.object(disk, 'check_volume'))

    def test_archive_becomes_an_unnamed_local_layout_without_implicit_tags(self):
        archive = self.root / 'input.tar'
        cfg, digest = example_archive(archive, repeated=True)
        layout = self.root / 'layout'
        expected = oci_input.unpack(archive, layout, manifest=digest, config=cfg)
        self.assertEqual(expected, cfg[7:])
        self.assertNotIn('old', (layout / 'index.json').read_text())
        self.assertEqual(len(list((layout / 'blobs/sha256').iterdir())), 3)
        with self.assertRaises(FileExistsError):
            oci_input.unpack(archive, layout)
        with self.assertRaisesRegex(ValueError, 'manifest'):
            oci_input.unpack(archive, self.root / 'wrong', manifest='0' * 64)
        with self.assertRaisesRegex(ValueError, 'image ID'):
            oci_input.unpack(archive, self.root / 'wrong-image', config='sha256:' + '0' * 64)

    def test_hashes_the_same_stream_including_bytes_past_the_tar_terminator(self):
        archive = self.root / 'input.tar'
        cfg, _ = example_archive(archive, repeated=True)
        with archive.open('ab') as stream:
            stream.write(bytes(2 << 20))
        checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
        with patch.object(Path, 'open', autospec=True, side_effect=Path.open) as opened:
            actual = oci_input.unpack(archive, self.root / 'layout', config=cfg, checksum=checksum)
            self.assertEqual(actual, cfg[7:])
            self.assertEqual(sum(args[0] == archive for args, _ in opened.call_args_list), 1)
        with archive.open('ab') as stream:
            stream.write(b'x')
        with patch.object(oci_input.subprocess, 'check_output') as pull, self.assertRaisesRegex(ValueError, 'checksum'):
            oci_input.load(['buildah'], archive, env={'TMPDIR': str(self.root)}, checksum=checksum)
        pull.assert_not_called()
        self.assertEqual(set(self.root.iterdir()), {self.disk, archive, self.root / 'layout'})

    def test_no_path_escape_links_or_mismatched_blobs(self):
        def link(tar, _add, _digest):
            item = tarfile.TarInfo('blobs/sha256/' + '0' * 64)
            item.type = tarfile.SYMTYPE
            item.linkname = '../../../outside'
            tar.addfile(item)

        archive = self.root / 'image.tar'
        for bad in (link, lambda t, add, _: add('../outside', b'data'),
                    lambda t, add, digest: add('blobs/sha256/' + digest, b'altered'),
                    lambda t, add, _: add('blobs/sha256/' + 'e' * 64, b'bad')):
            with self.subTest(bad=bad):
                example_archive(archive, bad=bad)
                with patch.object(oci_input.subprocess, 'check_output') as pull, self.assertRaises(ValueError):
                    oci_input.load(['buildah'], archive, env={'TMPDIR': str(self.root)})
                pull.assert_not_called()
                self.assertFalse((self.root / 'outside').exists())
                self.assertEqual(set(self.root.iterdir()), {self.disk, archive})

    def test_generation_does_not_write_to_system_disk(self):
        new = output.export_parent(self.target)
        self.assertEqual(new, self.cache / 'generated')
        self.assertEqual(new.stat().st_mode & 0o777, 0o700)
        self.assertEqual(output.export_parent(self.target, new / 'sub/cpu.tar'), new / 'sub')
        with self.assertRaisesRegex(RuntimeError, 'data disk'):
            output.export_parent(self.target, self.target / 'new.tar')
        self.assertFalse(self.target.exists())

    def test_aliases_and_protected_inputs_fail_before_building(self):
        retained = self.cache / 'history-01'
        retained.mkdir()
        alias = self.disk / 'old'
        alias.symlink_to(retained)
        with self.assertRaisesRegex(RuntimeError, 'reserved'):
            output.export_parent(self.target, alias / 'new/other.tar')
        self.assertEqual(list(retained.iterdir()), [])
        (self.cache / 'generated').symlink_to(retained)
        with self.assertRaisesRegex(RuntimeError, 'private'):
            output.export_parent(self.target)

    def test_gpu_assembly_reserves_commit_space_only_on_the_control_data_disk(self):
        reserve = output.GPU_BUILD_SPACE + output.scratch.MIN_FREE
        with patch.object(output.shutil, 'disk_usage') as disk_usage:
            disk_usage.return_value.free = reserve - 1
            with self.assertRaisesRegex(RuntimeError, 'GPU build'):
                output.export_parent(self.target, gpu_build=True)
            disk_usage.assert_called_once_with(self.disk)
            self.assertEqual(list(self.cache.iterdir()), [])
            # Inspecting an existing image doesn't allocate the large layer.
            self.assertEqual(output.export_parent(self.target), self.cache / 'generated')
            disk_usage.return_value.free = reserve
            self.assertEqual(output.export_parent(self.target, gpu_build=True), self.cache / 'generated')

    def test_shared_store_must_stay_on_the_private_disk(self):
        store = self.root / 'storage'
        data = self.cache / 'buildah/storage'
        data.parent.mkdir(mode=0o700)
        data.mkdir(mode=0o700)
        store.symlink_to(data)
        self.assertEqual(output.archive_disk.check_build_store(store), data)
        store.unlink()
        store.mkdir(mode=0o700)
        with self.assertRaisesRegex(RuntimeError, 'Buildah'):
            output.archive_disk.check_build_store(store)
        data.chmod(0o755)
        with self.assertRaisesRegex(RuntimeError, 'private'):
            output.archive_disk.check_build_store(store)

    def test_existing_file_and_dangling_link_are_never_overwritten(self):
        existing, dangling = self.disk / 'old.tar', self.disk / 'missing.tar'
        existing.touch()
        dangling.symlink_to(self.disk / 'unknown')
        for path in existing, dangling:
            with self.subTest(path=path), self.assertRaises(FileExistsError):
                output.export_parent(self.target, path)


# A stand-in that cannot access the Buildah store. Check the inputs of
# each command and optionally fail after writing a partial file.
FAKE = """#!/bin/sh
set -eu
test -d "$TMPDIR"
test "$(dirname "$TMPDIR")" = "$TEST_PARENT"
if [ "$1" = --root ]; then
  if [ "$2" = "$TMPDIR/store" ]; then
    test "$3 $4 $5 $6" = "--runroot $TMPDIR/run --storage-driver overlay"
    mkdir -p "$TMPDIR/store"
    shift 6
  else
    shift 4
  fi
fi
echo "$1" >> "$TEST_LOG"
case "$1" in
  unshare)
    test "$*" = "unshare rm --one-file-system -rf -- $TMPDIR"
    test -d "$TMPDIR/store" || test -f "$TMPDIR/smoke-user.sh"
    rm -rf -- "$TMPDIR" ;;
  from)
    test "$2 $3" = "--pull=never localhost/gpu-verification:local"
    echo isolated-fixture ;;
  run)
    test "$2 $3 $4" = "--network none --user"
    echo "$5" >> "$TEST_LOG"
    test -f "$TMPDIR/smoke-user.sh" && test -f "$TMPDIR/ensure-dev.sh"
    test "$(stat -c %a "$TMPDIR")" = 700
    test "$(stat -c %a "$TMPDIR/ensure-dev.sh")" = 644
    test "$(stat -c %a "$TMPDIR/smoke-user.sh")" = 644
    if [ "$TEST_CASE" = error ]; then exit 17; fi ;;
  rm) test "$2" = isolated-fixture ;;
  pull)
    test "$2" = -q
    case "$3" in oci:*) ;; *) exit 7 ;; esac
    test -f "${3#oci:}/index.json"
    echo "$TEST_BASE_ID" ;;
  tag)
    if [ "$TEST_CASE" = restore ]; then
      python3 -IB - "$TEST_INVENTORY" "$2" "$3" <<'PY'
import json, sys
from pathlib import Path
file = Path(sys.argv[1])
rows = json.loads(file.read_text())
rows.append({'names': [sys.argv[3]], 'id': 'sha256:' + sys.argv[2]})
file.write_text(json.dumps(rows))
PY
    fi ;;
  images) cat "$TEST_INVENTORY" ;;
  bud)
    test "$2 $3 $4 $5 $6" = "--network none --pull=never --layers=false --force-rm"
    while [ "$1" != --iidfile ]; do shift; done
    if [ "$5" = "$TMPDIR/context" ]; then
      test -f "$5/Dockerfile" && test -f "$5/workspace-monitor.py"
      test -f "$5/workspace-status.py"
      if [ "$TEST_CASE" = error ]; then exit 14; fi
    fi
    echo local-id > "$2" ;;
  push)
    test "$2" = local-id
    test "$3" = "oci-archive:$TMPDIR/image.tar:lab.local/cpu-dev:offline"
    printf output > "$TMPDIR/image.tar"
    chmod 0644 "$TMPDIR/image.tar"
    if [ "$TEST_CASE" = error ]; then exit 13; fi
    if [ "$TEST_CASE" = race ]; then printf original > "$IMAGE_ARCHIVE"; fi ;;
  *) exit 20 ;;
esac
"""


class ImageScripts(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.out = root / 'target'
        self.build = root / 'deploy/workspace-images'
        self.log = root / 'commands'
        self.store = root / '.local/share/containers/storage'
        self.store.mkdir(parents=True)
        self.inventory = root / 'inventory.json'
        versions = json.loads((BUILD / 'versions.json').read_text())['series']
        self.records = []
        for key in versions['pytorch-gpu']['bases']:
            pin = versions[key]['image']
            self.records.append({'names': [pin['reference']], 'id': pin['id']})
        self.inventory.write_text(json.dumps(self.records))
        self.archive = root / 'source.oci.tar'
        self.base_id, _ = example_archive(self.archive, repeated=True)
        self.fake = root / 'buildah'
        self.fake.write_text(FAKE)
        self.fake.chmod(0o700)

        # Use the real output helper, in a disposable non-control checkout.
        helper = root / 'scripts/review/local/oci_output.py'
        helper.parent.mkdir(parents=True)
        helper.write_text(
            "import socket; socket.gethostname = lambda: 'workstation'\n"
            + Path(output.__file__).read_text()
        )
        shutil.copy(output.scratch.__file__, helper.parent)
        shutil.copy(oci_input.__file__, helper.parent)
        (root / 'scripts/operations').mkdir()
        for dependency in ('archive_disk.py', 'archive_read.py'):
            shutil.copy(REVIEW.parent / 'operations' / dependency, root / 'scripts/operations')
        for flavor in ('cpu-dev', 'gpu-dev'):
            (self.build / flavor).mkdir(parents=True)
            shutil.copy(BUILD / flavor / 'build.sh', self.build / flavor)
        for file in ('gpu-dev/Dockerfile', 'offline_inputs.py', 'gpu-dev/smoke-entrypoints.sh',
                     'gpu-dev/smoke-user.sh', 'versions.json'):
            shutil.copy(BUILD / file, self.build / file)
        for file in ('cpu-dev/offline/node/node-v24.22.3-linux-x64.tar.xz',
                     'cpu-dev/offline/agents/node_modules/.bin/codex',
                     'cpu-dev/offline/agents/node_modules/.bin/claude',
                     'cpu-dev/offline/agents/node_modules/.bin/dsh',
                     '../workspace-observability-r31/workspace-status.py',
                     '../workspace-observability-r31/workspace-monitor.py'):
            path = self.build / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch(mode=0o700)

    def invoke(self, flavor, case, name='', tag='localhost/gpu-verification:local', smoke=False):
        args = [tag] if flavor == 'gpu-dev' else []
        script = 'smoke-entrypoints.sh' if smoke else 'build.sh'
        if smoke:
            args.append(str(self.fake))
        env = dict(PATH=f'{self.fake.parent}:/usr/bin:/bin', HOME=str(self.fake.parent),
                   TEST_INVENTORY=str(self.inventory), TEST_LOG=str(self.log),
                   TEST_PARENT=str(self.out), TEST_CASE=case, IMAGE_ARCHIVE=name,
                   VSCODE_OCI=str(self.archive), JUPYTER_OCI=str(self.archive), TEST_BASE_ID=self.base_id)
        return subprocess.run(['/bin/sh', self.build / flavor / script, *args], capture_output=True,
                              text=True, env=env, timeout=10)

    def test_completed_exports_are_private_unique_and_match_the_printed_digest(self):
        for _ in range(2):
            ret = self.invoke('cpu-dev', 'success')
            self.assertEqual(ret.returncode, 0, ret.stderr)
            path = next(line.split('=', 1)[1] for line in ret.stdout.splitlines() if line.startswith('oci_archive='))
            self.assertEqual(Path(path).read_bytes(), b'output')
            self.assertEqual(Path(path).stat().st_mode & 0o777, 0o600)
            self.assertIn('oci_sha256=' + hashlib.sha256(b'output').hexdigest(), ret.stdout)
        self.assertEqual(len(list(self.out.iterdir())), 2)

    def test_partial_archive_and_lost_publish_race(self):
        path = self.out / 'user selected.oci.tar'
        self.assertEqual(self.invoke('cpu-dev', 'error', str(path)).returncode, 13)
        self.assertEqual(list(self.out.iterdir()), [])
        self.assertNotEqual(self.invoke('cpu-dev', 'race', str(path)).returncode, 0)
        self.assertEqual(path.read_bytes(), b'original')
        self.assertEqual(list(self.out.iterdir()), [path])
        before = self.log.read_bytes()
        self.assertNotEqual(self.invoke('cpu-dev', 'success', str(path)).returncode, 0)
        self.assertEqual(before, self.log.read_bytes())

    def test_gpu_pins_and_existing_output_are_checked_before_build(self):
        for records, tag in [
                (self.records, 'lab.local/cpu-dev:r15k'),
                (self.records, 'lab.local/gpu-dev:latest'),
                (self.records + [{'names': ['localhost/dev:again'], 'id': 'previous'}], 'dev:again'),
                (self.records[1:], 'lab.local/gpu-dev:next'),
                ([dict(self.records[0], id='changed'), self.records[1]], 'lab.local/gpu-dev:next'),
        ]:
            self.inventory.write_text(json.dumps(records))
            with self.subTest(tag=tag, size=len(records)):
                ret = self.invoke('gpu-dev', 'success', tag=tag)
                self.assertNotEqual(ret.returncode, 0)
                self.assertNotIn('bud', self.log.read_text().splitlines())
                self.assertEqual(list(self.out.iterdir()), [])

    def test_two_uid_smoke_cleans_scratch_and_temporary_container_even_on_failure(self):
        for case, status, commands in [
            ('success', 0, ['run', '31011:31011', 'run', '31012:31012']),
            ('error', 17, ['run', '31011:31011']),
        ]:
            self.log.write_text('')
            ret = self.invoke('gpu-dev', case, smoke=True)
            self.assertEqual(ret.returncode, status, ret.stderr)
            self.assertEqual(self.log.read_text().splitlines(), ['from', *commands, 'rm', 'unshare'])
            self.assertEqual(list(self.out.iterdir()), [])

    def test_changed_recipe_or_incomplete_archive_digest_prevents_a_build(self):
        path = self.build / 'gpu-dev/Dockerfile'
        source = path.read_text()
        path.write_text(source.replace('FROM lab.local/cpu-dev:r15k', 'FROM lab.local/cpu-dev:other'))
        ret = self.invoke('gpu-dev', 'success')
        self.assertIn('Dockerfile and offline base list differ', ret.stderr)
        path.write_text(source)
        versions = self.build / 'versions.json'
        data = json.loads(versions.read_text())
        data['series']['cuda-dev']['image']['ociArchiveSha256'] = 'truncated'
        versions.write_text(json.dumps(data))
        ret = self.invoke('gpu-dev', 'success')
        self.assertIn('expected an offline archive checksum', ret.stderr)
        self.assertNotIn('bud', self.log.read_text().splitlines())
        self.assertEqual(list(self.out.iterdir()), [])

    def test_explicit_base_recovery_fills_only_missing_names_and_never_builds(self):
        data = json.loads((self.build / 'versions.json').read_text())
        candidate = data['series']['cuda-dev']['image']
        candidate.update(id=self.base_id, ociArchive=str(self.archive),
                         ociArchiveSha256=hashlib.sha256(self.archive.read_bytes()).hexdigest())
        (self.build / 'versions.json').write_text(json.dumps(data))
        args = ('gpu-dev', 'restore')
        refused = self.invoke(*args, tag='--restore-bases')
        self.assertNotEqual(refused.returncode, 0)
        self.assertNotIn('pull', self.log.read_text())
        self.inventory.write_text(json.dumps(self.records[1:]))
        for _ in range(2):
            ret = self.invoke(*args, tag='--restore-bases')
            self.assertEqual(ret.returncode, 0, ret.stderr)
        log = self.log.read_text().splitlines()
        self.assertEqual(log.count('pull'), 1)
        self.assertEqual(log.count('tag'), 1)
        self.assertNotIn('bud', log)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_gpu_scratch_removed_on_success_and_failure(self):
        for case, code in [('error', 14), ('success', 0)]:
            ret = self.invoke('gpu-dev', case)
            self.assertEqual(ret.returncode, code, ret.stderr)
            self.assertEqual(self.log.read_text().splitlines()[-2:], ['images', 'bud'])
            self.assertEqual(list(self.out.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
