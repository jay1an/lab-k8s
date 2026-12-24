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

NC1 = "Tmp-Nc1-9x"
NC2 = "Tmp-Nc2-9x"


class TargetedNextcloudTest(unittest.TestCase):
    def setUp(self):
        self.work = support.temp_workspace("w4-r50-targeted.")
        self.addCleanup(support.cleanup, self.work)
        self.state = support.make_single_state(self.work)
        self.plan = json.loads((self.state / "plan.json").read_text())
        self.host = self.plan["nextcloud"]["host"]
        self.hostname = urllib.parse.urlsplit(self.host).hostname
        self.root = self.plan["nextcloud"]["root"]
        self.ca, self.cert, self.key = support.make_certs(self.work, dns_names=[self.hostname])
        self.bundle = support.trust_bundle(self.ca, self.work / "bundle.crt")
        self.data = self.work / "data"
        self.data.mkdir()
        (self.data / "from-workspace.txt").write_bytes(b"workspace-content\n")
        self.service = support.Service(
            self.work, self.state, self.data, self.ca, self.cert, self.key, port=8443,
        )
        self.service.start()
        self.bad = None
        self.addCleanup(self._stop_services)

    def _stop_services(self):
        if self.bad is not None:
            self.bad.stop()
        self.service.stop()

    def _case(self):
        central = pathlib.Path(os.environ.get("C", "/home/jay1an/coder/development"))
        library = central / "deploy/platform/nextcloud/library"
        review = central / "target/review-r45.Q8MXYK2w"
        if not (library / "integration_test.py").is_file() or not (review / "prep.sh").is_file():
            raise unittest.SkipTest("central isolated Nextcloud cache is unavailable")
        sys.path[:0] = [str(library), str(central / "scripts/review")]
        from integration_test import Case
        from local.scratch import scratch_parent
        # Avoid unpacking Nextcloud into the control plane's etcd disk. The
        # bundled PHP launcher needs an executable directory, not /dev/shm.
        return Case(str(review), temp_parent=scratch_parent())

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

    def _occ_code(self, case, *args):
        result = subprocess.run([
            str(case.instance / "php"), str(case.instance / "nextcloud" / "occ"), *args,
        ], cwd=case.instance / "nextcloud", capture_output=True, text=True)
        return result.returncode, result.stdout + result.stderr

    def test_scoped_nextcloud_access_with_global_local_disabled(self):
        case = self._case()
        self.addCleanup(case.cleanup)
        case.setup()
        self._add_user(case, "nc-1", NC1)
        self._add_user(case, "nc-2", NC2)
        case.occ("group:adduser", "lab-students", "nc-1")
        case.occ("config:system:set", "default_certificates_bundle_path", "--value", str(self.bundle))
        case.occ("config:system:set", "allow_local_remote_servers", "--value", "false", "--type", "boolean")
        case.occ("security:certificates:import", str(self.ca))
        support.install_test_resolve(case, self.hostname)
        self._restart_nextcloud(case)
        self.assertEqual(
            case.occ("config:system:get", "allow_local_remote_servers").stdout.strip(), "false",
        )

        # Establish the native NC34 DAV path evidence before installing the app.
        exchange_credential = json.loads((self.state / "nextcloud-credential.json").read_text())
        case.occ(
            "files_external:create", "native-probe", "dav", "password::password",
            "--applicable-user=nc-1",
            "--config", "host=https://127.0.0.1:8443/nc-1",
            "--config", "root=" + self.root,
            "--config", "secure=true",
            "--config", "user=" + exchange_credential["username"],
            "--config", "password=" + exchange_credential["password"],
        )
        native_mounts = json.loads(case.occ("files_external:list", "--output=json").stdout)
        native = next(m for m in native_mounts if m["mount_point"].strip("/") == "native-probe")
        native_code, native_body = case.get(
            "nc-1", NC1, "/remote.php/dav/files/nc-1/native-probe/from-workspace.txt",
        )
        self.assertNotEqual(native_code, 200, "native core DAV unexpectedly bypassed local policy")
        self.assertIn(b"local access rules", native_body)
        case.occ("files_external:delete", str(native["mount_id"]), "--yes")

        support.install_lab_exchange_app(case)
        self._restart_nextcloud(case)
        self.assertEqual(json.loads(case.occ("lab_exchange_dav:list").stdout), [])
        occ = lambda args: case.occ(*args)
        applied = support.nc.apply_mount(occ, self.state)
        self.assertEqual(applied["backend"], "lab-exchange-dav")
        self.assertEqual(applied["user"], "nc-1")
        mount_id = applied["mount_id"]
        self.assertTrue(support.nc.verify_mount(occ, self.state)["ok"])
        scopes = json.loads(case.occ("lab_exchange_dav:list").stdout)
        self.assertEqual(len(scopes), 1)
        self.assertEqual(scopes[0]["host"], urllib.parse.urlsplit(self.host).netloc +
                         urllib.parse.urlsplit(self.host).path)

        quoted = urllib.parse.quote(support.nc.MOUNT_NAME)
        path = "/remote.php/dav/files/nc-1/" + quoted + "/from-workspace.txt"
        code, body = case.get("nc-1", NC1, path)
        self.assertEqual((code, body), (200, b"workspace-content\n"))
        self.assertIn(support.nc.MOUNT_NAME, urllib.parse.unquote(self._root_propfind(case, "nc-1", NC1).text))
        self.assertNotIn(support.nc.MOUNT_NAME, urllib.parse.unquote(self._root_propfind(case, "nc-2", NC2).text))

        cloud = self.work / "cloud.txt"
        cloud.write_bytes(b"cloud-content\n")
        self.assertEqual(case.dav(
            "nc-1", NC1, "PUT", "/remote.php/dav/files/nc-1/" + quoted + "/cloud.txt", data=cloud,
        ), 201)
        self.assertEqual((self.data / "cloud.txt").read_bytes(), b"cloud-content\n")
        code, body = case.get("nc-1", NC1, "/remote.php/dav/files/nc-1/" + quoted + "/cloud.txt")
        self.assertEqual((code, body), (200, b"cloud-content\n"))

        # Browser uploads set metadata after the content is published. A
        # successful PUT alone is insufficient: check backing bytes and DAV.
        train = self.work / "train.py"
        url = "/remote.php/dav/files/nc-1/" + quoted + "/train.py"
        for payload, status in ((b"print('train')\n", 201), (b"print('second run')\n", 204)):
            train.write_bytes(payload)
            self.assertEqual(case.dav(
                "nc-1", NC1, "PUT", url, data=train,
                headers={"X-OC-Mtime": "1700000000", "X-OC-Ctime": "1699999999"},
            ), status)
            self.assertEqual((self.data / "train.py").read_bytes(), payload)
            self.assertEqual(case.get("nc-1", NC1, url), (200, payload))

        self._check_chunk_completion(case, quoted)

        self.assertIn(case.dav("nc-1", NC1, "MKCOL", "/remote.php/dav/files/nc-1/Documents"), (201, 405))
        document = self.work / "document.txt"
        document.write_bytes(b"documents-content\n")
        self.assertIn(case.dav(
            "nc-1", NC1, "PUT", "/remote.php/dav/files/nc-1/Documents/document.txt", data=document,
        ), (201, 204))
        self.assertEqual(
            case.get("nc-1", NC1, "/remote.php/dav/files/nc-1/datasets/existing.txt"),
            (200, b"old-dataset\n"),
        )

        # Normal Web UI page loads under the same global-disabled setting.
        session = self._login(case, "nc-1", NC1)
        page = session.get(
            case.base + "/index.php/apps/files/?dir=" +
            urllib.parse.quote("/" + support.nc.MOUNT_NAME) + "&view=files",
            allow_redirects=True, timeout=20,
        )
        self.assertEqual(page.status_code, 200)
        self.assertIn('data-user="nc-1"', page.text)

        refreshed = support.nc.refresh_mount(occ, self.state)
        self.assertLess(refreshed["elapsed_seconds"], 30)

        # Proxy must be bypassed only for the pinned host; target remains reachable.
        case.occ("config:system:set", "proxy", "--value", "http://127.0.0.1:9")
        self._restart_nextcloud(case)
        self.assertEqual(case.get("nc-1", NC1, path), (200, b"workspace-content\n"))
        case.occ("config:system:set", "proxy", "--value", "")
        self._restart_nextcloud(case)

        # Invalid internal/non-target scopes are rejected by the app interface.
        for bad_args in (
            ("--user=nc-1", "--host-url=https://127.0.0.1:8443/nc-1", "--root=" + self.root),
            ("--user=nc-1", "--host-url=" + self.host, "--root=/wrong"),
            ("--user=nc-1", "--host-url=https://" + self.hostname + ":9443/nc-1", "--root=" + self.root),
            ("--user=nc-1", "--host-url=https://" + self.hostname + ":8443/nc-2", "--root=" + self.root),
        ):
            code, _ = self._occ_code(case, "lab_exchange_dav:allow", *bad_args)
            self.assertNotEqual(code, 0)

        # The generated nextcloud_remove path: revoke the plan and remove only
        # the bound mount; Documents and the shared library must survive.
        support.ctl.revoke_state(self.state)
        removed = support.nc.remove_mount(occ, self.state)
        self.assertTrue(removed["removed"])
        self.assertEqual(json.loads(case.occ("lab_exchange_dav:list").stdout), [])
        self.assertTrue(support.nc.verify_mount(occ, self.state)["ok"])
        self.assertEqual(
            case.get("nc-1", NC1, "/remote.php/dav/files/nc-1/Documents/document.txt"),
            (200, b"documents-content\n"),
        )
        self.assertEqual(
            case.get("nc-1", NC1, "/remote.php/dav/files/nc-1/datasets/existing.txt"),
            (200, b"old-dataset\n"),
        )
        self.assertEqual(case.get("nc-1", NC1, path)[0], 404)
        self.assertTrue((self.data / "from-workspace.txt").exists())
        self.assertEqual(self._root_propfind(case, "nc-2", NC2).status_code, 207)

        # Re-authorize the same state and use the exchange_revoke orchestrator
        # for the second real Nextcloud removal path under global-local-off.
        support.ctl.rollback_state(self.state, 1)
        reapplied = support.nc.apply_mount(occ, self.state)
        self.assertTrue(reapplied["ok"])

        # Wrong certificate must fail closed even though the host is allowlisted.
        self.service.stop()
        bad_work = self.work / "bad-cert"
        bad_work.mkdir()
        bad_ca, bad_cert, bad_key = support.make_certs(bad_work, dns_names=[self.hostname])
        self.bad = support.Service(
            self.work, self.state, self.data, bad_ca, bad_cert, bad_key, port=8443,
        )
        self.bad.start()
        code, _ = case.get("nc-1", NC1, path)
        self.assertNotEqual(code, 200)
        self.bad.stop()
        self.bad = None

        self.service.start()
        adapters = support.LocalServiceAdapters(
            self.service, occ=occ, probe_path="from-workspace.txt",
        )
        job = support.revoke.revoke(
            self.state, 1, reapplied["mount_id"], adapters, support.ctl,
            full_account=False, timeout=2.0, delays=(0,), sleep=lambda _: None,
        )
        self.assertEqual(job["phase"], "complete")
        self.assertIsNone(self.service.proc)
        self.assertEqual(json.loads(case.occ("lab_exchange_dav:list").stdout), [])
        self.assertTrue(support.nc.verify_mount(occ, self.state)["ok"])
        self.assertEqual(
            case.get("nc-1", NC1, "/remote.php/dav/files/nc-1/Documents/document.txt"),
            (200, b"documents-content\n"),
        )
        self.assertEqual(
            case.get("nc-1", NC1, "/remote.php/dav/files/nc-1/datasets/existing.txt"),
            (200, b"old-dataset\n"),
        )
        self.assertEqual(case.get("nc-1", NC1, path)[0], 404)
        self.assertTrue((self.data / "from-workspace.txt").exists())
        self.assertEqual(self._root_propfind(case, "nc-2", NC2).status_code, 207)

    def _check_chunk_completion(self, case, mount):
        # The browser also sets the original timestamp when it assembles
        # several pieces via MOVE. Use the isolated instance's storage only.
        parts = (b"#" + b"x" * (5 * 1024 * 1024 - 2) + b"\n", b"print('done')\n")
        upload = "/remote.php/dav/uploads/nc-1/exchange-chunk-test"
        target = "/remote.php/dav/files/nc-1/" + mount + "/chunked.py"
        headers = {"Destination": case.base + target, "OC-Total-Length": str(sum(map(len, parts)))}
        self.assertEqual(case.dav("nc-1", NC1, "MKCOL", upload, headers=headers), 201)
        for index, part in enumerate(parts, 1):
            chunk = self.work / ("part-%d" % index)
            chunk.write_bytes(part)
            self.assertIn(case.dav("nc-1", NC1, "PUT", upload + "/" + str(index),
                                   data=chunk, headers=headers), (201, 204))
        self.assertFalse((self.data / "chunked.py").exists())
        headers["X-OC-Mtime"] = "1700000000"
        self.assertEqual(case.dav("nc-1", NC1, "MOVE", upload + "/.file", headers=headers), 201)
        expected = b"".join(parts)
        self.assertEqual((self.data / "chunked.py").read_bytes(), expected)
        self.assertEqual(case.get("nc-1", NC1, target), (200, expected))

    def test_scope_commands_validate_exact_service(self):
        case = self._case()
        self.addCleanup(case.cleanup)
        case.setup()
        self._add_user(case, "nc-1", NC1)
        support.install_test_resolve(case, self.hostname)
        support.install_lab_exchange_app(case)
        self.assertEqual(json.loads(case.occ("lab_exchange_dav:list").stdout), [])
        self.assertEqual(self._occ_code(
            case, "lab_exchange_dav:allow", "--user=nc-1", "--host-url=" + self.host, "--root=" + self.root,
        )[0], 0)
        self.assertEqual(self._occ_code(
            case, "lab_exchange_dav:revoke", "--user=nc-1", "--host-url=" + self.host, "--root=" + self.root,
        )[0], 0)
        self.assertEqual(json.loads(case.occ("lab_exchange_dav:list").stdout), [])
        # A remaining scoped mount for the same user owns the scope; deleting
        # only the other mount must not revoke it.  The app listener performs
        # this check because exchange_revoke deletes through plain OCC.
        self.assertEqual(self._occ_code(
            case, "lab_exchange_dav:allow", "--user=nc-1", "--host-url=" + self.host, "--root=" + self.root,
        )[0], 0)
        for name in ("我的实验文件", "我的实验文件-2"):
            case.occ(
                "files_external:create", name, "lab-exchange-dav", "password::password",
                "--applicable-user=nc-1",
                "--config", "host=" + self.host,
                "--config", "root=" + self.root,
                "--config", "secure=true",
                "--config", "user=nc-1",
                "--config", "password=x",
            )
        mounts = json.loads(case.occ("files_external:list", "--output=json").stdout)
        first = next(m for m in mounts if m["mount_point"].strip("/") == "我的实验文件")
        second = next(m for m in mounts if m["mount_point"].strip("/") == "我的实验文件-2")
        case.occ("files_external:delete", str(first["mount_id"]), "--yes")
        self.assertEqual(len(json.loads(case.occ("lab_exchange_dav:list").stdout)), 1)
        case.occ("files_external:delete", str(second["mount_id"]), "--yes")
        self.assertEqual(json.loads(case.occ("lab_exchange_dav:list").stdout), [])


if __name__ == "__main__":
    unittest.main()
