#!/usr/bin/env python3
"""One-command isolated Nextcloud 34.0.6 + WebDAV + publisher integration test.

Uses only central prep.sh cache, a new temp directory, loopback HTTP, temporary SQLite DB/users.
No sudo, NAS, real Nextcloud, Coder, or production credentials.
"""
import argparse, hashlib, json, os, pathlib, shutil, signal, socket, subprocess, sys, tempfile, time, urllib.parse, uuid
from pathlib import Path

DEFAULT_REVIEW = "/home/jay1an/coder/development/target/review-r45.Q8MXYK2w"


def run(args, **kw):
    result = subprocess.run(args, capture_output=True, text=True, check=False, **kw)
    return result


def must(args, **kw):
    result = run(args, **kw)
    if result.returncode != 0:
        raise RuntimeError("command failed (%s): %s" % (result.returncode, " ".join(map(str, args))[:300] + "\n" + result.stderr[-500:]))
    return result


class Case:
    def __init__(self, review, *, temp_parent=None):
        self.review = Path(review)
        self.root = Path(tempfile.mkdtemp(prefix="r45lib-int.", dir=temp_parent))
        self.instance = self.root / "instance"
        self.server = None
        self.results = {}

    def occ(self, *args):
        return must([str(self.instance / "php"), str(self.instance / "nextcloud" / "occ"), *args], cwd=self.instance / "nextcloud")

    def dav(self, user, password, method, path, data=None, headers=None, timeout=120):
        args = ["curl", "--noproxy", "*", "-sS", "-u", "%s:%s" % (user, password), "-X", method,
                "--max-time", str(timeout), "-o", "/dev/null", "-w", "%{http_code}", "-H", "Accept: */*"]
        for key, value in (headers or {}).items():
            args += ["-H", key + ": " + value]
        if data is not None:
            args += ["-T", str(data)]
        args.append(self.base + path)
        return int(must(args).stdout.strip())

    def get(self, user, password, path, timeout=120):
        dest = self.root / ("get-" + uuid.uuid4().hex)
        result = must(["curl", "--noproxy", "*", "-sS", "-u", "%s:%s" % (user, password), "--max-time", str(timeout),
                       "-o", str(dest), "-w", "%{http_code}", self.base + path])
        code = int(result.stdout.strip())
        data = dest.read_bytes() if dest.exists() else b""
        dest.unlink(missing_ok=True)
        return code, data

    def publisher(self, config_path, extra=None):
        return must([sys.executable, str(LIBRARY / "publisher.py"), "--config", str(config_path), "--once", *(extra or [])],
                    cwd=self.instance / "nextcloud")

    def setup(self):
        shutil.rmtree(self.instance, ignore_errors=True)
        must(["bash", str(self.review / "prep.sh"), str(self.instance)])
        (self.instance / "data").mkdir()
        must([str(self.instance / "php"), "nextcloud/occ", "maintenance:install", "--database=sqlite",
              "--admin-user=admin", "--admin-pass=R45-Library-Temp-9x",
              "--data-dir=" + str(self.instance / "data")], cwd=self.instance)
        self.port = self._free_port()
        self.base = "http://127.0.0.1:%d" % self.port
        self.nas = self.root / "nas"
        for name in ("datasets", "models", ".lab-library-staging"):
            (self.nas / name).mkdir(parents=True)
        (self.nas / "datasets" / "existing.txt").write_text("old-dataset\n")
        (self.nas / "models" / "existing.txt").write_text("old-model\n")
        self.occ("group:add", "lab-students")
        for user, password in (("student1", "Tmp-Student1-9x"), ("student2", "Tmp-Student2-9x")):
            env = dict(os.environ, OC_PASS=password)
            must([str(self.instance / "php"), "nextcloud/occ", "user:add", "--password-from-env",
                  "--display-name", user, user, "--group", "lab-students"], cwd=self.instance, env=env)
        self.occ("config:system:set", "trusted_domains", "1", "--value", "127.0.0.1:%d" % self.port)
        self.occ("app:enable", "files_external")
        for name in ("datasets", "models"):
            self.occ("files_external:create", name, "local", "null::null", "--config", "datadir=" + str(self.nas / name),
                     "--applicable-group=lab-students")
        mounts = json.loads(self.occ("files_external:list", "--output=json").stdout)
        for mount in mounts:
            mount_id = mount.get("mount_id")
            for option, value in (("readonly", "true"), ("enable_sharing", "false"), ("filesystem_check_changes", "0")):
                self.occ("files_external:option", str(mount_id), option, value)
        self.occ("files:scan", "--all")
        self.server = subprocess.Popen([str(self.instance / "php"), "-d", "upload_max_filesize=256M", "-d", "post_max_size=256M",
                                        "-S", "127.0.0.1:%d" % self.port], cwd=self.instance / "nextcloud",
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            if run(["curl", "--noproxy", "*", "-sS", "-o", "/dev/null", "-w", "%{http_code}", self.base + "/status.php"]).stdout.strip() == "200":
                break
            time.sleep(0.2)
        else:
            raise RuntimeError("isolated HTTP server did not become ready")
        for user, password in (("student1", "Tmp-Student1-9x"), ("student2", "Tmp-Student2-9x")):
            for path in ("Library%20Uploads", "Library%20Uploads/datasets", "Library%20Uploads/models"):
                self.dav(user, password, "MKCOL", "/remote.php/dav/files/" + user + "/" + path)

    @staticmethod
    def _free_port():
        sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]; sock.close(); return port

    def upload(self, user, password, relative, data_file):
        return self.dav(user, password, "PUT", "/remote.php/dav/files/%s/Library%%20Uploads/%s" % (user, urllib.parse.quote(relative, safe="/")), data=data_file)

    def chunked(self, user, password, relative, data, chunks, upload_id):
        base = "/remote.php/dav/uploads/%s/%s" % (user, upload_id)
        self.dav(user, password, "MKCOL", base)
        size = len(data); chunk_size = max(1, (size + chunks - 1) // chunks)
        for index, start in enumerate(range(0, size, chunk_size)):
            path = self.root / ("chunk-" + uuid.uuid4().hex)
            path.write_bytes(data[start:start + chunk_size])
            code = self.dav(user, password, "PUT", base + "/%d" % index, data=path)
            if code not in (201, 204):
                raise RuntimeError("chunk PUT failed: %s" % code)
        code = self.dav(user, password, "MOVE", base + "/.file",
                        headers={"Destination": self.base + "/remote.php/dav/files/%s/%s" % (user, urllib.parse.quote(relative, safe="/"))})
        if code not in (201, 204):
            raise RuntimeError("chunk MOVE failed: %s" % code)

    def cleanup(self):
        if self.server:
            self.server.terminate()
            try:
                self.server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.server.kill()
        shutil.rmtree(self.root, ignore_errors=True)

    def execute(self):
        self.setup()
        self.results["http_status"] = run(["curl", "--noproxy", "*", "-sS", "-o", "/dev/null", "-w", "%{http_code}", self.base + "/status.php"]).stdout.strip()
        self.results["initial_public_read"] = self.dav("student1", "Tmp-Student1-9x", "GET", "/remote.php/dav/files/student1/datasets/existing.txt")
        # public existing operations
        existing = "/remote.php/dav/files/student1/datasets/existing.txt"
        (self.root / "new-data").write_text("new\n")
        self.results["public_put_existing"] = self.dav("student1", "Tmp-Student1-9x", "PUT", existing, data=self.root / "new-data")
        self.results["public_delete"] = self.dav("student1", "Tmp-Student1-9x", "DELETE", existing)
        self.results["public_move"] = self.dav("student1", "Tmp-Student1-9x", "MOVE", existing,
                                               headers={"Destination": self.base + "/remote.php/dav/files/student1/datasets/moved.txt"})
        self.results["public_copy"] = self.dav("student1", "Tmp-Student1-9x", "COPY", existing,
                                               headers={"Destination": self.base + "/remote.php/dav/files/student1/datasets/copied.txt"})
        # share write escalation attempt (should be refused; only status recorded)
        share = run(["curl", "--noproxy", "*", "-sS", "-u", "student1:Tmp-Student1-9x", "-H", "OCS-APIRequest: true",
                     "-X", "POST", "--data", "path=/datasets/existing.txt&shareType=0&shareWith=student2&permissions=31",
                     "-o", "/dev/null", "-w", "%{http_code}", self.base + "/ocs/v2.php/apps/files_sharing/api/v1/shares?format=json"])
        self.results["public_share_create_attempt"] = share.stdout.strip()
        self.results["public_old_bytes"] = self.get("student1", "Tmp-Student1-9x", "/remote.php/dav/files/student1/datasets/existing.txt")[1] == b"old-dataset\n"
        # publisher config with group-members command from actual OCC and a refresh hook that fails first
        self.refresh_marker = self.root / "refresh-attempts"
        self.refresh_script = self.root / "refresh.py"
        self.refresh_script.write_text("""import pathlib,subprocess,sys
p=pathlib.Path(sys.argv[1]); n=int(p.read_text()) if p.exists() else 0; p.write_text(str(n+1))
if n == 0: sys.exit(1)
raise SystemExit(subprocess.run(sys.argv[2:]).returncode)
""")
        self.config = self.root / "publisher.json"
        self.config.write_text(json.dumps({
            "inbox_root": str(self.instance / "data"), "nas_root": str(self.nas),
            "staging_root": str(self.nas / ".lab-library-staging"), "state_dir": str(self.root / "state"),
            "settle_seconds": 0, "refresh_timeout": 120,
            "refresh_command": [sys.executable, str(self.refresh_script), str(self.refresh_marker),
                                str(self.instance / "php"), str(self.instance / "nextcloud" / "occ"), "files:scan", "--all"],
            "submit_members_command": [str(self.instance / "php"), str(self.instance / "nextcloud" / "occ"),
                                       "group:list", "--output=json"],
            "submit_group": "lab-students"
        }))
        # upload and first publish (refresh failure persisted)
        new = self.root / "new.txt"; new.write_text("new-content\n")
        self.results["upload_new"] = self.upload("student1", "Tmp-Student1-9x", "datasets/new.txt", new)
        first = run([sys.executable, str(LIBRARY / "publisher.py"), "--config", str(self.config), "--once"], cwd=self.instance / "nextcloud")
        if first.returncode != 0:
            raise RuntimeError("first publisher failed: " + first.stderr[-500:])
        self.results["first_publish_output"] = first.stdout.strip().splitlines()
        self.results["refresh_attempts_after_failure"] = int(self.refresh_marker.read_text()) if self.refresh_marker.exists() else 0
        # restart publisher: must retry pending refresh even without a new publish
        second = run([sys.executable, str(LIBRARY / "publisher.py"), "--config", str(self.config), "--once"], cwd=self.instance / "nextcloud")
        if second.returncode != 0:
            raise RuntimeError("second publisher failed: " + second.stderr[-500:])
        self.results["refresh_attempts_after_restart"] = int(self.refresh_marker.read_text())
        third = run([sys.executable, str(LIBRARY / "publisher.py"), "--config", str(self.config), "--once"], cwd=self.instance / "nextcloud")
        self.results["refresh_attempts_after_success"] = int(self.refresh_marker.read_text())
        code, body = self.get("student1", "Tmp-Student1-9x", "/remote.php/dav/files/student1/datasets/new.txt")
        self.results["public_new_read"] = code; self.results["public_new_bytes"] = body == b"new-content\n"
        code, body = self.get("student2", "Tmp-Student2-9x", "/remote.php/dav/files/student2/datasets/new.txt")
        self.results["public_new_cross_user"] = code; self.results["public_new_cross_bytes"] = body == b"new-content\n"
        self.results["file_mode"] = oct((self.nas / "datasets" / "new.txt").stat().st_mode & 0o777)
        # models path, same publisher and read
        model_new = self.root / "model-new.txt"; model_new.write_text("model-new-content\n")
        self.results["models_upload"] = self.upload("student1", "Tmp-Student1-9x", "models/model-new.txt", model_new)
        mp = run([sys.executable, str(LIBRARY / "publisher.py"), "--config", str(self.config), "--once"], cwd=self.instance / "nextcloud")
        self.results["models_publish_return"] = mp.returncode
        mcode, mbody = self.get("student1", "Tmp-Student1-9x", "/remote.php/dav/files/student1/models/model-new.txt")
        self.results["models_public_read"] = mcode; self.results["models_public_bytes"] = mbody == b"model-new-content\n"
        # conflict
        conflict = self.root / "conflict.txt"; conflict.write_text("newer-conflict\n")
        self.upload("student2", "Tmp-Student2-9x", "datasets/new.txt", conflict)
        cf = run([sys.executable, str(LIBRARY / "publisher.py"), "--config", str(self.config), "--once"], cwd=self.instance / "nextcloud")
        self.results["conflict_publish_return"] = cf.returncode
        self.results["conflict_old_bytes_unchanged"] = (self.nas / "datasets" / "new.txt").read_bytes() == b"new-content\n"
        self.results["conflict_source_kept"] = (self.instance / "data/student2/files/Library Uploads/datasets/new.txt").read_bytes() == b"newer-conflict\n"
        rc, rbody = self.get("student2", "Tmp-Student2-9x", "/remote.php/dav/files/student2/Library%20Uploads/results/datasets/new.txt.json")
        self.results["conflict_result_code"] = rc
        try:
            result_doc = json.loads(rbody)
        except Exception:
            result_doc = {}
        self.results["conflict_result_status"] = result_doc.get("status")
        self.results["conflict_result_path"] = result_doc.get("path")
        self.results["conflict_result_no_absolute_path"] = str(self.root) not in rbody.decode(errors="replace") and "student1" not in rbody.decode(errors="replace")
        # papers and partial ignored
        paper = self.root / "paper.txt"; paper.write_text("paper\n")
        self.dav("student1", "Tmp-Student1-9x", "MKCOL", "/remote.php/dav/files/student1/Library%20Uploads/papers")
        self.upload("student1", "Tmp-Student1-9x", "papers/paper.txt", paper)
        (self.instance / "data/student1/files/Library Uploads/datasets/partial.part").write_text("partial")
        # concurrent same-name uploads and concurrent publishers
        a = self.root / "race-a"; a.write_bytes(b"race-a")
        b = self.root / "race-b"; b.write_bytes(b"race-b")
        self.upload("student1", "Tmp-Student1-9x", "datasets/race.txt", a)
        self.upload("student2", "Tmp-Student2-9x", "datasets/race.txt", b)
        p1 = subprocess.Popen([sys.executable, str(LIBRARY / "publisher.py"), "--config", str(self.config), "--once"], cwd=self.instance / "nextcloud", stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        p2 = subprocess.Popen([sys.executable, str(LIBRARY / "publisher.py"), "--config", str(self.config), "--once"], cwd=self.instance / "nextcloud", stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        o1, e1 = p1.communicate(timeout=120); o2, e2 = p2.communicate(timeout=120)
        self.results["concurrent_process_returns"] = [p1.returncode, p2.returncode]
        self.results["concurrent_conflict_observed"] = ('"conflict"' in (o1 + o2))
        self.results["concurrent_target"] = (self.nas / "datasets" / "race.txt").read_bytes().decode()
        self.results["papers_not_public"] = not (self.nas / "datasets" / "paper.txt").exists()
        self.results["partial_not_public"] = not (self.nas / "datasets" / "partial.part").exists()
        # chunked: interrupted then complete
        chunk_data = bytes(range(256)) * 1024  # 256 KiB
        uid = "chunk-" + uuid.uuid4().hex
        self.dav("student1", "Tmp-Student1-9x", "MKCOL", "/remote.php/dav/uploads/student1/" + uid)
        chunk_file = self.root / "chunk0"; chunk_file.write_bytes(chunk_data)
        interrupted_code = self.dav("student1", "Tmp-Student1-9x", "PUT", "/remote.php/dav/uploads/student1/%s/0" % uid, data=chunk_file)
        self.results["chunk_interrupted_put"] = interrupted_code
        ip = run([sys.executable, str(LIBRARY / "publisher.py"), "--config", str(self.config), "--once"], cwd=self.instance / "nextcloud")
        self.results["chunk_interrupted_publisher_return"] = ip.returncode
        self.results["chunk_interrupted_target_absent"] = not (self.nas / "datasets" / "chunked.bin").exists()
        self.chunked("student1", "Tmp-Student1-9x", "Library Uploads/datasets/chunked.bin", chunk_data + b"tail", 3, uid + "-done")
        self.results["chunk_move_ok"] = True
        ch = run([sys.executable, str(LIBRARY / "publisher.py"), "--config", str(self.config), "--once"], cwd=self.instance / "nextcloud")
        self.results["chunk_publish_return"] = ch.returncode
        code, body = self.get("student1", "Tmp-Student1-9x", "/remote.php/dav/files/student1/datasets/chunked.bin")
        self.results["chunk_public_read"] = code; self.results["chunk_public_bytes"] = body == chunk_data + b"tail"
        # 100 MiB direct upload
        large = self.root / "large-100m.bin"
        with open(large, "wb") as fh:
            for _ in range(100):
                fh.write(os.urandom(1024 * 1024))
        lcode = self.upload("student1", "Tmp-Student1-9x", "models/large-100m.bin", large)
        self.results["large_upload"] = lcode
        lg = run([sys.executable, str(LIBRARY / "publisher.py"), "--config", str(self.config), "--once"], cwd=self.instance / "nextcloud")
        self.results["large_publish_return"] = lg.returncode
        lcode, body = self.get("student1", "Tmp-Student1-9x", "/remote.php/dav/files/student1/models/large-100m.bin", timeout=300)
        self.results["large_public_read"] = lcode
        self.results["large_size"] = len(body) if lcode == 200 else None
        self.results["large_sha_match"] = lcode == 200 and hashlib.sha256(body).digest() == hashlib.sha256(large.read_bytes()).digest()
        # revoke student2 group membership: new files from student2 must not publish
        try:
            self.occ("group:removeuser", "lab-students", "student2")
            revoked = self.root / "revoked.txt"; revoked.write_text("revoked\n")
            # direct filesystem placement avoids needing public access after revocation
            (self.instance / "data/student2/files/Library Uploads/datasets/revoked.txt").write_text("revoked\n")
            rv = run([sys.executable, str(LIBRARY / "publisher.py"), "--config", str(self.config), "--once"], cwd=self.instance / "nextcloud")
            self.results["revoked_publish_return"] = rv.returncode
            self.results["revoked_target_absent"] = not (self.nas / "datasets" / "revoked.txt").exists()
        finally:
            self.occ("group:adduser", "lab-students", "student2")
        return self.results


LIBRARY = Path(__file__).resolve().parent


def validate(results):
    expected = {
        "http_status": "200", "initial_public_read": 200,
        "public_put_existing": 403, "public_delete": 403, "public_move": 403, "public_copy": 403,
        "public_share_create_attempt": "403", "public_old_bytes": True,
        "upload_new": 201, "public_new_read": 200, "public_new_cross_user": 200,
        "public_new_cross_bytes": True, "file_mode": "0o644",
        "models_upload": 201, "models_publish_return": 0, "models_public_read": 200,
        "models_public_bytes": True, "conflict_publish_return": 0,
        "conflict_old_bytes_unchanged": True, "conflict_source_kept": True,
        "conflict_result_code": 200, "conflict_result_status": "conflict",
        "conflict_result_path": "new.txt", "conflict_result_no_absolute_path": True,
        "concurrent_conflict_observed": True, "papers_not_public": True, "partial_not_public": True,
        "chunk_interrupted_target_absent": True, "chunk_interrupted_publisher_return": 0,
        "chunk_move_ok": True, "chunk_public_read": 200, "chunk_public_bytes": True,
        "large_upload": 201, "large_publish_return": 0, "large_public_read": 200,
        "large_size": 104857600, "large_sha_match": True,
        "refresh_attempts_after_failure": 1, "refresh_attempts_after_restart": 2,
        "refresh_attempts_after_success": 2,
        "revoked_publish_return": 0, "revoked_target_absent": True,
        "concurrent_process_returns": [0, 0],
    }
    failures = []
    for key, want in expected.items():
        if results.get(key) != want:
            failures.append("%s=%r (expected %r)" % (key, results.get(key), want))
    if results.get("concurrent_target") not in ("race-a", "race-b"):
        failures.append("concurrent_target=%r" % results.get("concurrent_target"))
    if failures:
        raise AssertionError("integration checks failed: " + "; ".join(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-dir", default=DEFAULT_REVIEW)
    parser.add_argument("--output", help="JSON result path")
    args = parser.parse_args()
    case = Case(args.review_dir)
    try:
        results = case.execute()
        text = json.dumps(results, indent=1, sort_keys=True) + "\n"
        if args.output:
            Path(args.output).write_text(text)
        print(text)
        validate(results)
    finally:
        case.cleanup()


if __name__ == "__main__":
    sys.exit(main())
