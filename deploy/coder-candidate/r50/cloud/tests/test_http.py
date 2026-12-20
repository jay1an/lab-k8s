import base64
import hashlib
import http.client
import json
import os
import pathlib
import ssl
import subprocess
import tempfile
import threading
import time
import unittest

import requests

import support

FIXTURES = support.ROOT / "tests" / "fixtures.json"
ONE = "11111111111111111111111111111111"
TWO = "22222222222222222222222222222222"
BINARY = lambda: pathlib.Path(os.environ.get("W4_EXCHANGE_BIN", str(support.ROOT / "bin" / "exchange-dav")))


class LoopbackHttpsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.master = support.temp_workspace("w4-r50-http.")
        cls.ca, cls.cert, cls.key = support.make_certs(cls.master)

    @classmethod
    def tearDownClass(cls):
        support.cleanup(cls.master)

    def setUp(self):
        self.work = pathlib.Path(tempfile.mkdtemp(dir=self.master, prefix="case-"))
        self.service = self.make_service(ONE, "one")

    def tearDown(self):
        try:
            self.service.stop()
        finally:
            support.cleanup(self.work)

    def make_service(self, storage_id, name):
        work = pathlib.Path(tempfile.mkdtemp(dir=self.master, prefix=name + "-"))
        state = support.make_state(work, FIXTURES, storage_id)
        service = support.Service(work, state, work / "data", self.ca, self.cert, self.key)
        service.start()
        return service

    @staticmethod
    def session(service, password=None):
        sess = requests.Session()
        sess.trust_env = False
        sess.verify = str(service.ca)
        sess.auth = (service.username, service.password if password is None else password)
        return sess

    @staticmethod
    def raw(service):
        context = ssl.create_default_context(cafile=str(service.ca))
        return http.client.HTTPSConnection("127.0.0.1", service.port, context=context, timeout=15)

    @staticmethod
    def basic(service, password=None):
        password = service.password if password is None else password
        return "Basic " + base64.b64encode(("%s:%s" % (service.username, password)).encode()).decode()

    def test_webdav_methods_and_streaming(self):
        s = self.session(self.service)
        options = s.options(self.service.base_url)
        self.assertEqual(options.status_code, 200)
        propfind = s.request("PROPFIND", self.service.base_url, headers={"Depth": "1"})
        self.assertEqual(propfind.status_code, 207)
        self.assertEqual(s.put(self.service.base_url + "hello.txt", data=b"hello").status_code, 201)
        self.assertEqual(s.get(self.service.base_url + "hello.txt").content, b"hello")
        self.assertEqual(s.request("PROPFIND", self.service.base_url, headers={"Depth": "1"}).status_code, 207)
        move = s.request("MOVE", self.service.base_url + "hello.txt", headers={
            "Destination": self.service.base_url + "moved.txt", "Overwrite": "T",
        })
        self.assertIn(move.status_code, (201, 204))
        self.assertEqual(s.get(self.service.base_url + "moved.txt").content, b"hello")
        self.assertEqual(s.delete(self.service.base_url + "moved.txt").status_code, 204)
        self.assertEqual(s.get(self.service.base_url + "moved.txt").status_code, 404)

        payload = bytes((i % 251 for i in range(4 * 1024 * 1024)))
        digest = hashlib.sha256(payload).hexdigest()
        def chunks():
            for start in range(0, len(payload), 17 * 1024):
                yield payload[start:start + 17 * 1024]
        put = s.put(self.service.base_url + "stream.bin", data=chunks(),
                    headers={"Content-Type": "application/octet-stream"})
        self.assertEqual(put.status_code, 201)
        response = s.get(self.service.base_url + "stream.bin", stream=True)
        self.assertEqual(response.status_code, 200)
        got = hashlib.sha256()
        for part in response.iter_content(13 * 1024):
            got.update(part)
        self.assertEqual(got.hexdigest(), digest)

    def test_same_name_conflict_and_directory_rename(self):
        s = self.session(self.service)
        self.assertEqual(s.put(self.service.base_url + "conflict-a.txt", data=b"A").status_code, 201)
        self.assertEqual(s.put(self.service.base_url + "conflict-b.txt", data=b"B").status_code, 201)
        conflict = s.request("MOVE", self.service.base_url + "conflict-b.txt", headers={
            "Destination": self.service.base_url + "conflict-a.txt", "Overwrite": "F",
        })
        self.assertEqual(conflict.status_code, 412)
        self.assertEqual(s.get(self.service.base_url + "conflict-a.txt").content, b"A")
        self.assertEqual(s.get(self.service.base_url + "conflict-b.txt").content, b"B")

        self.assertEqual(s.request("MKCOL", self.service.base_url + "folder").status_code, 201)
        self.assertEqual(s.put(self.service.base_url + "folder/item.txt", data=b"item").status_code, 201)
        moved = s.request("MOVE", self.service.base_url + "folder", headers={
            "Destination": self.service.base_url + "renamed", "Overwrite": "T",
        })
        self.assertIn(moved.status_code, (201, 204))
        self.assertEqual(s.get(self.service.base_url + "renamed/item.txt").content, b"item")

        # Two complete same-name streams must never produce a mixed file.
        results = []
        def upload(data):
            session = self.session(self.service)
            results.append(session.put(self.service.base_url + "race.bin", data=data, timeout=30).status_code)
        a = b"A" * (512 * 1024)
        b = b"B" * (512 * 1024)
        threads = [threading.Thread(target=upload, args=(a,)), threading.Thread(target=upload, args=(b,))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertGreaterEqual(results.count(201), 1)
        self.assertTrue(all(code in (201, 423) for code in results), results)
        final = s.get(self.service.base_url + "race.bin").content
        self.assertIn(final, (a, b))

    def test_disconnect_special_paths_and_symlink(self):
        s = self.session(self.service)
        self.service.data.mkdir(parents=True, exist_ok=True)
        outside = self.work / "outside.txt"
        outside.write_text("outside-secret")
        os.symlink(outside, self.service.data / "escape.txt")
        os.mkfifo(self.service.data / "pipe")
        self.assertGreaterEqual(s.get(self.service.base_url + "escape.txt", timeout=5).status_code, 400)
        self.assertGreaterEqual(s.get(self.service.base_url + "pipe", timeout=5).status_code, 400)
        listing = s.request("PROPFIND", self.service.base_url, headers={"Depth": "1"})
        self.assertEqual(listing.status_code, 207)
        self.assertNotIn("escape.txt", listing.text)
        self.assertNotIn("pipe", listing.text)
        self.assertNotIn("outside-secret", listing.text)

        conn = self.raw(self.service)
        path = self.service.prefix + "/half.txt"
        conn.putrequest("PUT", path)
        conn.putheader("Authorization", self.basic(self.service))
        conn.putheader("Content-Length", "100000")
        conn.endheaders()
        conn.send(b"partial")
        conn.close()
        for _ in range(40):
            if s.get(self.service.base_url + "half.txt").status_code == 404:
                break
            time.sleep(0.1)
        else:
            self.fail("disconnected upload appeared as a file")

    def test_generation_revocation_and_abrupt_shutdown(self):
        s = self.session(self.service)
        self.assertEqual(s.put(self.service.base_url + "keep.txt", data=b"keep").status_code, 201)
        old_password = self.service.password
        conn = self.raw(self.service)
        path = self.service.prefix + "/revoked-upload.bin"
        conn.putrequest("PUT", path)
        conn.putheader("Authorization", self.basic(self.service, old_password))
        conn.putheader("Content-Length", "200000")
        conn.endheaders()
        conn.send(b"x" * 1000)
        time.sleep(0.2)
        support.ctl.rotate_state(self.service.state)
        new_cred = json.loads((self.service.state / "nextcloud-credential.json").read_text())
        self.service.password = new_cred["password"]
        try:
            conn.send(b"y" * 199000)
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError, OSError):
            pass
        conn.close()
        for _ in range(50):
            if self.session(self.service).get(self.service.base_url + "revoked-upload.bin").status_code == 404:
                break
            time.sleep(0.1)
        else:
            self.fail("revoked in-flight upload was published")
        self.assertEqual(self.session(self.service, old_password).get(self.service.base_url + "keep.txt").status_code, 401)
        self.assertEqual(self.session(self.service).get(self.service.base_url + "keep.txt").content, b"keep")

        # A second service proves an abrupt process shutdown leaves no final file.
        second = self.make_service(TWO, "two")
        try:
            raw = self.raw(second)
            path = second.prefix + "/shutdown.bin"
            raw.putrequest("PUT", path)
            raw.putheader("Authorization", self.basic(second))
            raw.putheader("Content-Length", "100000")
            raw.endheaders()
            raw.send(b"partial")
            second.stop(kill=True)
            raw.close()
            second.start()
            self.assertEqual(self.session(second).get(second.base_url + "shutdown.bin").status_code, 404)
            leftovers = [p.name for p in second.data.iterdir() if p.name.startswith(".w4-exchange-upload-")]
            self.assertEqual(leftovers, [])
        finally:
            second.stop()

    def test_revoke_flow_aborts_inflight_upload_and_retires_service(self):
        s = self.session(self.service)
        self.assertEqual(s.put(self.service.base_url + "keep.txt", data=b"keep").status_code, 201)
        conn = self.raw(self.service)
        path = self.service.prefix + "/orchestrated-upload.bin"
        conn.putrequest("PUT", path)
        conn.putheader("Authorization", self.basic(self.service))
        conn.putheader("Content-Length", "200000")
        conn.endheaders()
        conn.send(b"x" * 1000)

        def finish():
            time.sleep(0.2)
            try:
                conn.send(b"y" * 199000)
            except (BrokenPipeError, ConnectionResetError, ssl.SSLError, OSError):
                pass
            finally:
                conn.close()

        uploader = threading.Thread(target=finish)
        uploader.start()
        adapters = support.LocalServiceAdapters(self.service, probe_path="keep.txt")
        job = support.revoke.revoke(
            self.service.state, 1, 41, adapters, support.ctl,
            timeout=2.0, poll=0.01, delays=(0,), sleep=lambda _: None,
        )
        uploader.join(timeout=10)
        self.assertEqual(job["phase"], "complete")
        self.assertFalse((self.service.data / "orchestrated-upload.bin").exists())
        leftovers = [p.name for p in self.service.data.iterdir()
                     if p.name.startswith(".w4-exchange-upload-")]
        self.assertEqual(leftovers, [])
        self.assertEqual((self.service.data / "keep.txt").read_bytes(), b"keep")
        self.assertIsNone(self.service.proc)

    def test_two_user_isolation_and_startup_mount_gate(self):
        second = self.make_service(TWO, "two")
        try:
            s1 = self.session(self.service)
            s2 = self.session(second)
            self.assertEqual(s1.put(self.service.base_url + "user-one.txt", data=b"one").status_code, 201)
            self.assertEqual(s2.put(second.base_url + "user-two.txt", data=b"two").status_code, 201)
            self.assertEqual(s1.get(self.service.base_url + "user-one.txt").content, b"one")
            self.assertEqual(s2.get(second.base_url + "user-two.txt").content, b"two")
            self.assertEqual(self.session(self.service).get(second.base_url + "user-one.txt").status_code, 401)
            self.assertEqual(self.session(second).get(second.base_url + "user-two.txt").status_code, 200)
            self.assertEqual(self.session(second).get(second.base + self.service.prefix + "/user-one.txt").status_code, 404)
            self.assertEqual(s1.put(second.base_url + "steal.txt", data=b"x").status_code, 401)
            self.assertFalse((second.data / "user-one.txt").exists())

            # Default startup must refuse a data directory that is not a mount.
            data = pathlib.Path(tempfile.mkdtemp(dir=self.work, prefix="not-a-mount-"))
            env = dict(os.environ)
            env.pop("W4_EXCHANGE_TEST_MOUNTINFO", None)
            result = subprocess.run([
                str(BINARY()), "--listen=127.0.0.1:%d" % support.free_port(),
                "--data-dir=" + str(data), "--auth-file=" + str(self.service.state / "auth.json"),
                "--tls-cert=" + str(self.ca), "--tls-key=" + str(self.key),
                "--expected-uid=%d" % os.geteuid(), "--expected-fstype=nfs4",
                "--expected-source=" + self.service.volume_handle,
            ], env=env, capture_output=True, text=True, timeout=15)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("not a mount point", result.stderr + result.stdout)

            # The process also rejects a volume-root mount, wrong permissions
            # and a local filesystem presented at the subPath.
            def run_mount_case(data_dir, info_path, env_extra):
                env2 = dict(os.environ)
                env2.pop("W4_EXCHANGE_TEST_MOUNTINFO", None)
                env2.update(env_extra)
                return subprocess.run([
                    str(BINARY()), "--listen=127.0.0.1:%d" % support.free_port(),
                    "--data-dir=" + str(data_dir), "--auth-file=" + str(self.service.state / "auth.json"),
                    "--tls-cert=" + str(self.ca), "--tls-key=" + str(self.key),
                    "--mountinfo-file=" + str(info_path),
                    "--expected-uid=%d" % os.geteuid(), "--expected-fstype=nfs4",
                    "--expected-source=" + self.service.volume_handle,
                ], env=env2, capture_output=True, text=True, timeout=15)

            root_mount = pathlib.Path(tempfile.mkdtemp(dir=self.work, prefix="root-mount-"))
            os.chmod(root_mount, 0o700)
            root_info = support.mountinfo(root_mount, self.work / "root-mountinfo",
                                          support.NFS_HOST + ":/" + self.service.volume_handle, root="/")
            root_result = run_mount_case(root_mount, root_info,
                                         {"W4_EXCHANGE_TEST_MOUNTINFO": "1"})
            self.assertNotEqual(root_result.returncode, 0)
            self.assertIn("volume root", root_result.stderr + root_result.stdout)

            mode_mount = pathlib.Path(tempfile.mkdtemp(dir=self.work, prefix="mode-mount-"))
            os.chmod(mode_mount, 0o755)
            mode_info = support.mountinfo(mode_mount, self.work / "mode-mountinfo",
                                          support.NFS_HOST + ":/" + self.service.volume_handle + "/files", root="/")
            mode_result = run_mount_case(mode_mount, mode_info,
                                         {"W4_EXCHANGE_TEST_MOUNTINFO": "1"})
            self.assertNotEqual(mode_result.returncode, 0)
            self.assertIn("0700", mode_result.stderr + mode_result.stdout)

            local_mount = pathlib.Path(tempfile.mkdtemp(dir=self.work, prefix="local-mount-"))
            os.chmod(local_mount, 0o700)
            local_info = self.work / "local-mountinfo"
            local_info.write_text(
                "100 1 0:50 / %s rw,relatime - ext4 %s:/%s/files rw\n" %
                (local_mount, support.NFS_HOST, self.service.volume_handle)
            )
            local_result = run_mount_case(local_mount, local_info,
                                          {"W4_EXCHANGE_TEST_MOUNTINFO": "1"})
            self.assertNotEqual(local_result.returncode, 0)
            self.assertIn("fstype", local_result.stderr + local_result.stdout)
        finally:
            second.stop()


if __name__ == "__main__":
    unittest.main()
