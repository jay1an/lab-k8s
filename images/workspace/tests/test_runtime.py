import base64
import importlib.util
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("workspace_runtime", ROOT / "cpu/runtime.py")
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)


def synthetic_key():
    blob = struct.pack(">I", 11) + b"ssh-ed25519" + struct.pack(">I", 32) + b"a" * 32
    return "ssh-ed25519 " + base64.b64encode(blob).decode()


class IdentityTests(unittest.TestCase):
    def test_identity_must_match_the_kernel_and_have_no_extra_groups(self):
        env = {"LAB_WORKSPACE_UID": "10042", "LAB_WORKSPACE_GID": "10043"}
        self.assertEqual(runtime.identity(env, 10042, 10043, [10043]), (10042, 10043, 2222))
        for uid, gid, groups in [(0, 0, []), (10041, 10043, []), (10042, 10043, [0])]:
            with self.assertRaises(runtime.ContractError):
                runtime.identity(env, uid, gid, groups)

    def test_reject_invalid_ids_and_ports_before_rendering_configuration(self):
        for value in ["0", "9999", "65534", "010042", "-1", "2147483648", "10042\nPort 22"]:
            with self.assertRaises(runtime.ContractError):
                runtime.identity({"LAB_WORKSPACE_UID": value, "LAB_WORKSPACE_GID": "10043"}, 10042, 10043, [])
        env = {"LAB_WORKSPACE_UID": "10042", "LAB_WORKSPACE_GID": "10043"}
        for port in ["22", "0", "65536", "2222\nPermitRootLogin yes"]:
            with self.assertRaises(runtime.ContractError):
                runtime.identity(dict(env, LAB_SSH_PORT=port), 10042, 10043, [])
        self.assertEqual(runtime.identity(dict(env, LAB_SSH_PORT="65534"), 10042, 10043, [])[2], 65534)

    def test_nss_preserves_system_accounts_and_rejects_collisions(self):
        passwd, group = runtime.nss_files("root:x:0:0:root:/root:/bin/bash\n", "root:x:0:\n", 10042, 10043)
        self.assertIn("root:x:0:0:", passwd)
        self.assertIn("dev:x:10042:10043:Workspace:/home/dev:/usr/local/bin/lab-workspace-shell", passwd)
        self.assertIn("dev:x:10043:", group)
        for passwd_input, group_input in [("other:x:10042:2:a:/tmp:/bin/sh", ""), ("", "other:x:10043:"), ("dev:x:1:1:a:/tmp:/bin/sh", "")]:
            with self.assertRaises(runtime.ContractError):
                runtime.nss_files(passwd_input, group_input, 10042, 10043)

    def test_mount_checks_require_exact_decoded_mount_points(self):
        mounts = "10 2 0:1 / /home/dev rw - nfs4 server:volume rw\n11 2 0:2 / /run/lab-workspace rw - tmpfs tmpfs rw"
        self.assertTrue(runtime.mounted_at(Path("/home/dev"), mounts))
        self.assertFalse(runtime.mounted_at(Path("/home"), mounts))
        self.assertFalse(runtime.mounted_at(Path("/home/dev-other"), mounts))
        self.assertTrue(runtime.mounted_at(Path("/a b"), r"1 0 0:1 / /a\040b rw - tmpfs tmpfs rw"))


class KeyTests(unittest.TestCase):
    def test_only_valid_plain_ed25519_keys_are_accepted(self):
        key = synthetic_key()
        self.assertEqual(runtime.public_keys("# owner keys\n" + key + " label\n" + key), key + "\n")
        for invalid in ["", "# only a comment", "ssh-ed25519 AAAA", key.replace("ssh-ed25519", "ssh-rsa", 1), 'command="evil" ' + key, "-----BEGIN OPENSSH PRIVATE KEY-----"]:
            with self.assertRaises(runtime.ContractError):
                runtime.public_keys(invalid)

    def test_home_permissions_are_checked_without_mutating_files(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "home"
            home.mkdir(mode=0o700)
            marker = home / "my-data"
            marker.write_text("keep")
            runtime.private_directory(home, os.getuid(), os.getgid(), home=True)
            home.chmod(0o2770)
            runtime.private_directory(home, os.getuid(), os.getgid(), home=True)
            with self.assertRaises(runtime.ContractError):
                runtime.private_directory(home, os.getuid(), os.getgid())
            home.chmod(0o777)
            with self.assertRaises(runtime.ContractError):
                runtime.private_directory(home, os.getuid(), os.getgid(), home=True)
            link = Path(directory) / "link"
            link.symlink_to(home, target_is_directory=True)
            with self.assertRaises(runtime.ContractError):
                runtime.private_directory(link, os.getuid(), os.getgid(), home=True)
            self.assertEqual(marker.read_text(), "keep")

    def test_atomic_file_replacement_does_not_follow_an_old_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / "personal-data"
            marker.write_bytes(b"keep")
            target = root / "passwd"
            target.symlink_to(marker)
            runtime.atomic_private_file(target, b"new")
            self.assertEqual(marker.read_bytes(), b"keep")
            self.assertFalse(target.is_symlink())
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)

    @unittest.skipUnless(shutil.which("ssh-keygen") and Path("/usr/sbin/sshd").exists(), "native OpenSSH tools missing")
    def test_staging_and_native_openssh_config_parser(self):
        # This tests portable key parsing/configuration only, NOT the Linux image,
        # NSS preload, authentication or container mount handling.
        with tempfile.TemporaryDirectory(prefix="lab-image-config-") as directory:
            root = Path(directory)
            hostkey = root / "hostkey"
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(hostkey)], check=True)
            keys = root / "authorized_keys"
            keys.write_text(hostkey.with_suffix(".pub").read_text())
            keys.chmod(0o600)
            output = root / "runtime"
            output.mkdir(mode=0o700)
            output.chmod(0o2700)  # Simulate inheritance from an fsGroup emptyDir.
            template = (ROOT / "cpu/sshd_config.in").read_text()
            with mock.patch.object(runtime.subprocess, "run", wraps=subprocess.run) as runner:
                runtime.stage_inputs(output, os.getuid(), os.getgid(), keys, hostkey, "root:x:0:0:root:/root:/bin/bash\n", "root:x:0:\n", template, 2222)
                keygen_environment = runner.call_args.kwargs["env"]
                self.assertEqual(keygen_environment["LD_PRELOAD"], runtime.NSS_LIBRARY)
                self.assertEqual(keygen_environment["NSS_WRAPPER_PASSWD"], str(output / "passwd"))
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o700)
            for name in ["passwd", "group", "ssh_host_ed25519_key", "sshd_config"]:
                self.assertEqual(stat.S_IMODE((output / name).stat().st_mode), 0o600)
            command = ["/usr/sbin/sshd", "-T", "-f", str(output / "sshd_config")]
            config = subprocess.check_output(command, text=True, stderr=subprocess.PIPE)
            for setting in ["passwordauthentication no", "permitrootlogin no", "kbdinteractiveauthentication no", "authenticationmethods publickey", "strictmodes yes", "allowtcpforwarding local", "allowagentforwarding no", "allowusers dev"]:
                self.assertIn(setting, config)
            self.assertEqual(hostkey.read_bytes(), (output / "ssh_host_ed25519_key").read_bytes())
            link = root / "projected-hostkey"
            link.symlink_to(hostkey)
            runtime.protected_input_file(link, os.getuid(), os.getgid(), secret=True)
            hostkey.chmod(0o644)
            with self.assertRaises(runtime.ContractError):
                runtime.stage_inputs(output, os.getuid(), os.getgid(), keys, hostkey, "", "", template, 2222)
            hostkey.chmod(0o600)
            bad = root / "bad-hostkey"
            bad.write_text("not a host private key")
            with self.assertRaises(runtime.ContractError):
                runtime.stage_inputs(output, os.getuid(), os.getgid(), keys, bad, "", "", template, 2222)


if __name__ == "__main__":
    unittest.main()
