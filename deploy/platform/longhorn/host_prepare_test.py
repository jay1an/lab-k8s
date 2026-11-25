#!/usr/bin/env python3
"""Focused tests for guards before privileged host preparation."""
import importlib.util
import pathlib
import tarfile
import unittest
from types import SimpleNamespace
from unittest import mock

spec = importlib.util.spec_from_file_location("host_prepare", pathlib.Path(__file__).with_name("host_prepare.py"))
ops = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ops)


class Guards(unittest.TestCase):
    def test_missing_data_mount_does_not_fall_back_to_root(self):
        with self.assertRaises(ValueError):
            ops.validate_mount({"target": "/", "uuid": "expected", "fstype": "ext4", "options": "rw"}, "expected")

    def test_wrong_data_ssd_is_rejected(self):
        with self.assertRaises(ValueError):
            ops.validate_mount({"target": "/data", "uuid": "other", "fstype": "ext4", "options": "rw"}, "expected")

    def test_readonly_data_is_rejected(self):
        with self.assertRaises(ValueError):
            ops.validate_mount({"target": "/data", "uuid": "expected", "fstype": "ext4", "options": "ro"}, "expected")

    def test_control_cannot_be_prepared_as_compute(self):
        with mock.patch.object(ops.socket, "gethostname", return_value="lab-control-01"), mock.patch.object(ops, "run") as run:
            with self.assertRaises(ValueError):
                ops.inspect(pathlib.Path("."), "compute")
            run.assert_not_called()

    def test_failed_preflight_does_not_run_install_or_import(self):
        with mock.patch.object(ops.os, "geteuid", return_value=0), mock.patch.object(ops, "inspect", side_effect=ValueError("mount missing")), mock.patch.object(ops, "run") as run:
            with self.assertRaises(ValueError):
                ops.prepare(pathlib.Path("."), "compute")
            run.assert_not_called()

    def test_nonroot_execute_does_not_mutate(self):
        with mock.patch.object(ops.os, "geteuid", return_value=1000), mock.patch.object(ops, "inspect") as inspect:
            with self.assertRaises(ValueError):
                ops.prepare(pathlib.Path("."), "compute")
            inspect.assert_not_called()

    def test_mount_lost_during_package_setup_does_not_create_storage(self):
        report = {"host": "lab-t4-01", "data_uuid": "expected", "missing_packages": []}
        with mock.patch.object(ops.os, "geteuid", return_value=0), mock.patch.object(ops, "inspect", side_effect=[report, ValueError("mount lost")]), mock.patch.object(ops, "install_missing"), mock.patch.object(ops, "run", return_value=SimpleNamespace(stdout="iscsiadm version 2.1.9")), mock.patch.object(ops.shutil, "which", return_value="/usr/bin/tool"), mock.patch.object(ops, "managed_directory") as mkdir:
            with self.assertRaises(ValueError):
                ops.prepare(pathlib.Path("."), "compute")
            mkdir.assert_not_called()

    def test_anonymous_init_archive_gets_an_explicit_base(self):
        args = ops.import_args(pathlib.Path("init.tar"), {"base_name": "lab.local/cpu-dev"})
        self.assertIn("--digests", args)
        self.assertEqual(args[args.index("--base-name") + 1], "lab.local/cpu-dev")

    def test_init_alias_requires_matching_actual_content(self):
        table = "REF TYPE DIGEST SIZE\nimported application/vnd.oci.image.manifest.v1+json sha256:expected 1MiB\n"
        self.assertEqual(ops.image_with_digest(table, "sha256:expected"), "imported")

    def test_init_alias_rejects_a_different_image(self):
        table = "other application/vnd.oci.image.manifest.v1+json sha256:other 1MiB\n"
        self.assertIsNone(ops.image_with_digest(table, "sha256:expected"))

    def test_oci_stream_excludes_download_scratch_manifests(self):
        members = [tarfile.TarInfo(n) for n in ("./oci-layout", "./index.json", "./blobs/sha256/abc", "./manifest.json", "./index-manifest.json")]
        kept = ops.oci_members(members)
        self.assertEqual([b.name for a, b in kept], ["oci-layout", "index.json", "blobs/sha256/abc"])

    def test_oci_stream_rejects_traversal(self):
        with self.assertRaises(ValueError):
            ops.oci_members([tarfile.TarInfo("blobs/../../outside")])

    def test_oci_stream_rejects_links(self):
        link = tarfile.TarInfo("blobs/sha256/link")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/shadow"
        with self.assertRaises(ValueError):
            ops.oci_members([link])

    def test_nas_listener_check_does_not_need_self_client_firewall_access(self):
        with mock.patch.object(ops, "run", return_value=SimpleNamespace(stdout="LISTEN 0 64 192.168.1.205:2049 0.0.0.0:*\n")), mock.patch.object(ops.socket, "create_connection", side_effect=TimeoutError) as connect:
            ops.verify_nfs_listener()
            connect.assert_not_called()

    def test_nas_listener_check_rejects_loopback_only_or_another_port(self):
        for output in ("LISTEN 0 64 127.0.0.1:2049 0.0.0.0:*\n", "LISTEN 0 64 192.168.1.205:20490 0.0.0.0:*\n", ""):
            with self.subTest(output=output), mock.patch.object(ops, "run", return_value=SimpleNamespace(stdout=output)):
                with self.assertRaises(ValueError):
                    ops.verify_nfs_listener()

    def test_nas_listener_command_failure_is_not_success(self):
        with mock.patch.object(ops, "run", side_effect=ops.subprocess.CalledProcessError(1, ["ss"])):
            with self.assertRaises(ops.subprocess.CalledProcessError):
                ops.verify_nfs_listener()


if __name__ == "__main__":
    unittest.main()
