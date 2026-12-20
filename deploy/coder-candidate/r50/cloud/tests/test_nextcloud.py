import html
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import unittest
import urllib.parse

import requests

import support

FIXTURES = support.ROOT / "tests" / "fixtures.json"
ONE = "11111111111111111111111111111111"
NC1 = "Tmp-Nc1-9x"
NC2 = "Tmp-Nc2-9x"


class NextcloudExchangeTest(unittest.TestCase):
    def setUp(self):
        self.work = support.temp_workspace("w4-r50-nextcloud.")
        self.addCleanup(support.cleanup, self.work)
        self.ca, self.cert, self.key = support.make_certs(self.work)
        self.port = support.free_port()
        self.bundle = support.trust_bundle(self.ca, self.work / "ca-bundle.crt")
        self.state = support.make_state(
            self.work, FIXTURES, ONE,
            test_base="https://127.0.0.1:%d" % self.port,
        )
        self.data = self.work / "data"
        self.data.mkdir()
        (self.data / "from-workspace.txt").write_bytes(b"workspace-content\n")
        self.service = support.Service(
            self.work, self.state, self.data, self.ca, self.cert, self.key, port=self.port,
        )
        self.service.start()

    def tearDown(self):
        self.service.stop()

    def _case(self):
        central = pathlib.Path(os.environ.get("C", "/home/jay1an/coder/development"))
        library = central / "deploy/platform/nextcloud/library"
        review = central / "target/review-r45.Q8MXYK2w"
        if not (library / "integration_test.py").is_file() or not (review / "prep.sh").is_file():
            raise unittest.SkipTest("central isolated Nextcloud cache is unavailable")
        sys.path.insert(0, str(library))
        from integration_test import Case
        return Case(str(review))

    def _add_user(self, case, uid, password):
        env = dict(os.environ, OC_PASS=password)
        subprocess.run([
            str(case.instance / "php"), str(case.instance / "nextcloud" / "occ"),
            "user:add", "--password-from-env", "--display-name", uid, uid,
        ], cwd=case.instance / "nextcloud", env=env, check=True,
           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _restart_nextcloud(self, case):
        case.server.terminate()
        case.server.wait(timeout=5)
        case.server = subprocess.Popen([
            str(case.instance / "php"), "-d", "upload_max_filesize=256M",
            "-d", "post_max_size=256M", "-d", "curl.cainfo=" + str(self.bundle),
            "-S", "127.0.0.1:%d" % case.port,
        ], cwd=case.instance / "nextcloud", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            result = subprocess.run([
                "curl", "--noproxy", "*", "-sS", "-o", "/dev/null", "-w", "%{http_code}",
                case.base + "/status.php",
            ], capture_output=True, text=True)
            if result.stdout.strip() == "200":
                return
            time.sleep(0.2)
        raise RuntimeError("isolated Nextcloud restart did not become ready")

    def _occ(self, case):
        return lambda args: case.occ(*args)

    def _login(self, case, uid, password):
        session = requests.Session()
        session.trust_env = False
        page = session.get(case.base + "/login", timeout=15)
        token = html.unescape(re.search(r'data-requesttoken="([^"]+)"', page.text)[1])
        result = session.post(
            case.base + "/login",
            data={"user": uid, "password": password, "requesttoken": token},
            headers={"Origin": case.base, "requesttoken": token},
            timeout=15, allow_redirects=False,
        )
        self.assertIn(result.status_code, (301, 302, 303))
        self.assertNotIn("login", result.headers.get("Location", ""))
        csrf = session.get(case.base + "/csrftoken", timeout=10).json()["token"]
        session.headers.update({"requesttoken": csrf, "OCS-APIRequest": "true"})
        return session

    def _root_propfind(self, case, uid, password):
        session = requests.Session()
        session.trust_env = False
        session.auth = (uid, password)
        return session.request(
            "PROPFIND", case.base + "/remote.php/dav/files/" + uid + "/",
            headers={"Depth": "1"}, timeout=20,
        )

    def test_mount_refresh_revoke_rollback(self):
        case = self._case()
        try:
            case.setup()
            for uid, password in (("nc-1", NC1), ("nc-2", NC2)):
                self._add_user(case, uid, password)
            case.occ("config:system:set", "default_certificates_bundle_path", "--value", str(self.bundle))
            case.occ("config:system:set", "allow_local_remote_servers", "--value", "true", "--type", "boolean")
            case.occ("security:certificates:import", str(self.ca))
            self._restart_nextcloud(case)

            occ = self._occ(case)
            applied = support.nc.apply_mount(occ, self.state)
            self.assertTrue(applied["ok"])
            self.assertEqual(applied["user"], "nc-1")
            self.assertEqual(applied["mount"], "我的实验文件")
            verified = support.nc.verify_mount(occ, self.state)
            self.assertTrue(verified["ok"])
            self.assertTrue(verified["mount_present"])
            self.assertTrue("我的实验文件" in urllib.parse.unquote(self._root_propfind(case, "nc-1", NC1).text))
            self.assertNotIn("我的实验文件", urllib.parse.unquote(self._root_propfind(case, "nc-2", NC2).text))

            quoted = urllib.parse.quote("我的实验文件")
            path = "/remote.php/dav/files/nc-1/" + quoted + "/from-workspace.txt"
            code, body = case.get("nc-1", NC1, path)
            self.assertEqual((code, body), (200, b"workspace-content\n"))
            cloud = self.work / "from-cloud.txt"
            cloud.write_bytes(b"cloud-content\n")
            self.assertEqual(case.dav("nc-1", NC1, "PUT",
                                      "/remote.php/dav/files/nc-1/" + quoted + "/from-cloud.txt",
                                      data=cloud), 201)
            self.assertEqual((self.data / "from-cloud.txt").read_bytes(), b"cloud-content\n")

            (self.data / "workspace-refresh.txt").write_bytes(b"refresh-content\n")
            immediate, _ = case.get("nc-1", NC1, "/remote.php/dav/files/nc-1/" + quoted + "/workspace-refresh.txt")
            print("refresh without explicit scan status", immediate, flush=True)
            refreshed = support.nc.refresh_mount(occ, self.state)
            print("refresh elapsed seconds", refreshed["elapsed_seconds"], flush=True)
            self.assertLess(refreshed["elapsed_seconds"], 30)
            code, body = case.get("nc-1", NC1, "/remote.php/dav/files/nc-1/" + quoted + "/workspace-refresh.txt")
            self.assertEqual((code, body), (200, b"refresh-content\n"))

            # A short-lived writer represents the workspace side of the shared
            # files subdirectory; after it exits the DAV/Nextcloud path remains.
            last = self.data / "last.bin"
            subprocess.run([
                sys.executable, "-IB", "-c",
                "import pathlib,sys; pathlib.Path(sys.argv[1]).write_bytes(sys.stdin.buffer.read())",
                str(last),
            ], input=b"last-before-workspace-stop\n", check=True)
            code, body = case.get("nc-1", NC1, "/remote.php/dav/files/nc-1/" + quoted + "/last.bin")
            self.assertEqual((code, body), (200, b"last-before-workspace-stop\n"))

            self.assertIn(case.dav("nc-1", NC1, "MKCOL", "/remote.php/dav/files/nc-1/Documents"), (201, 405))
            document = self.work / "keep.txt"
            document.write_bytes(b"documents-content\n")
            self.assertIn(case.dav(
                "nc-1", NC1, "PUT", "/remote.php/dav/files/nc-1/Documents/keep.txt", data=document,
            ), (201, 204))
            self.assertEqual(
                case.get("nc-1", NC1, "/remote.php/dav/files/nc-1/Documents/keep.txt"),
                (200, b"documents-content\n"),
            )

            # Use the revocation orchestrator. The local adapter still has to
            # confirm the old DAV credential is rejected before deleting the
            # mount, and it retires the local service only after the mount is gone.
            adapters = support.LocalServiceAdapters(
                self.service, occ=occ, probe_path="from-workspace.txt",
            )
            job = support.revoke.revoke(
                self.state, 1, applied["mount_id"], adapters, support.ctl,
                full_account=False, timeout=2.0, delays=(0,), sleep=lambda _: None,
            )
            self.assertEqual(job["phase"], "complete")
            self.assertIsNone(self.service.proc)
            self.assertTrue(support.nc.verify_mount(occ, self.state)["ok"])
            self.assertNotIn("我的实验文件", urllib.parse.unquote(self._root_propfind(case, "nc-1", NC1).text))
            self.assertEqual(
                case.get("nc-1", NC1, "/remote.php/dav/files/nc-1/Documents/keep.txt"),
                (200, b"documents-content\n"),
            )
            self.assertEqual(case.get("nc-1", NC1, path)[0], 404)
            self.assertFalse((self.state / "nextcloud-credential.json").exists())
            self.assertTrue((self.data / "from-workspace.txt").exists(), "revocation must retain the volume")

            support.ctl.rollback_state(self.state, 1)
            previous_test_mode = os.environ.get("W4_EXCHANGE_TEST_MODE")
            os.environ["W4_EXCHANGE_TEST_MODE"] = "1"
            try:
                support.ctl.rotate_state(self.state)
            finally:
                if previous_test_mode is None:
                    os.environ.pop("W4_EXCHANGE_TEST_MODE", None)
                else:
                    os.environ["W4_EXCHANGE_TEST_MODE"] = previous_test_mode
            self.service.password = json.loads(
                (self.state / "nextcloud-credential.json").read_text())["password"]
            self.service.start()
            reapplied = support.nc.apply_mount(occ, self.state)
            self.assertTrue(reapplied["ok"])
            code, body = case.get("nc-1", NC1, path)
            self.assertEqual((code, body), (200, b"workspace-content\n"))
            self.assertIn("我的实验文件", urllib.parse.unquote(self._root_propfind(case, "nc-1", NC1).text))
            self.assertTrue(support.nc.verify_mount(occ, self.state)["ok"])

            old_session = self._login(case, "nc-1", NC1)
            other_session = self._login(case, "nc-2", NC2)
            self.assertEqual(
                old_session.get(case.base + "/remote.php/dav/files/nc-1/Documents/keep.txt",
                                allow_redirects=False, timeout=15).status_code,
                200,
            )
            other_ok = other_session.request(
                "PROPFIND", case.base + "/remote.php/dav/files/nc-2/",
                headers={"Depth": "0"}, allow_redirects=False, timeout=15,
            )
            self.assertEqual(other_ok.status_code, 207)
            full = support.LocalServiceAdapters(
                self.service, occ=occ, probe_path="from-workspace.txt",
                nextcloud_base=case.base, old_session=old_session, other_session=other_session,
            )
            job = support.revoke.revoke(
                self.state, 2, reapplied["mount_id"], full, support.ctl,
                full_account=True, timeout=2.0, delays=(0,), sleep=lambda _: None,
            )
            self.assertEqual(job["phase"], "complete")
            self.assertIn("account_disabled", job["confirmed"])
            old_status = old_session.get(
                case.base + "/remote.php/dav/files/nc-1/Documents/keep.txt",
                allow_redirects=False, timeout=15,
            ).status_code
            other_after = other_session.request(
                "PROPFIND", case.base + "/remote.php/dav/files/nc-2/",
                headers={"Depth": "0"}, allow_redirects=False, timeout=15,
            )
            self.assertIn(old_status, (401, 403))
            self.assertEqual(other_after.status_code, 207)
            self.assertTrue(support.nc.verify_mount(occ, self.state)["ok"])
            self.assertFalse((self.state / "nextcloud-credential.json").exists())
            self.assertIsNone(self.service.proc)
            self.assertTrue((self.data / "from-workspace.txt").exists(), "revocation must retain the volume")
        finally:
            case.cleanup()


if __name__ == "__main__":
    unittest.main()
