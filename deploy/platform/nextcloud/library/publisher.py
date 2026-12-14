#!/usr/bin/env python3
"""Publish complete new files from per-user Nextcloud upload folders into NAS libraries.

Only <inbox>/<uid>/files/Library Uploads/{datasets,models}/... is scanned. Files are copied to
a staging directory on the same NAS filesystem and atomically hard-linked into the read-only
library with link(2), so an existing target is never overwritten. On success the source is kept
and recorded; on conflict both the existing target and the source are kept.
"""
import argparse, contextlib, fcntl, hashlib, json, os, pathlib, shutil, stat, subprocess, sys, tempfile, threading, time

LIBRARIES = ("datasets", "models")
INBOX_REL = pathlib.Path("files") / "Library Uploads"
_PROCESS_LOCK = threading.Lock()


def log(event, **fields):
    print(json.dumps({"event": event, **fields}, sort_keys=True), flush=True)


def safe_component(name):
    return bool(name) and name not in (".", "..") and not name.startswith(".") and "/" not in name and "\x00" not in name


def file_identity(path):
    info = os.lstat(path)
    return {"size": info.st_size, "mtime_ns": info.st_mtime_ns,
            "ctime_ns": info.st_ctime_ns, "inode": info.st_ino}


def validate_tree(root):
    root = pathlib.Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("root must be a real directory: " + str(root))
    return root


class Publisher:
    def __init__(self, inbox_root, nas_root, staging_root, state_dir, submit_users,
                 refresh_command=None, settle_seconds=10, refresh_timeout=300,
                 file_mode=0o644, dir_mode=0o755, submit_members_command=None, submit_group=None):
        if file_mode & ~0o777 or dir_mode & ~0o777:
            raise ValueError("file_mode/dir_mode must be permission bits")
        self.inbox_root = validate_tree(inbox_root)
        self.nas_root = validate_tree(nas_root)
        self.staging_root = pathlib.Path(staging_root)
        if self.staging_root.is_symlink() or not self.staging_root.is_dir():
            raise ValueError("staging_root must be a real directory: " + str(staging_root))
        if os.stat(self.staging_root).st_dev != os.stat(self.nas_root).st_dev:
            raise ValueError("staging_root and nas_root must be on the same filesystem for atomic link")
        for library in LIBRARIES:
            target = self.nas_root / library
            if not target.is_dir() or target.is_symlink():
                raise ValueError("missing real library directory: " + str(target))
            if self.staging_root.is_relative_to(target):
                raise ValueError("staging_root must not be inside a public library")
        if any(not safe_component(uid) for uid in submit_users):
            raise ValueError("submit_users must contain safe uid values")
        if not submit_users and not submit_members_command:
            raise ValueError("submit_users or submit_members_command is required")
        if submit_group and not submit_members_command:
            raise ValueError("submit_group requires submit_members_command")
        self.submit_users = list(dict.fromkeys(submit_users))
        self.state_dir = pathlib.Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        if self.state_dir.is_symlink() or (self.state_dir.stat().st_mode & 0o077):
            # The state contains paths/hashes, not secrets, but should not be world-readable.
            os.chmod(self.state_dir, 0o700)
        self.state_path = self.state_dir / "state.json"
        self.state, self.pending_refresh = self._load_state()
        self.refresh_command = list(refresh_command) if refresh_command else None
        self.settle_seconds = float(settle_seconds)
        self.refresh_timeout = refresh_timeout
        self.file_mode = file_mode
        self.dir_mode = dir_mode
        self.submit_members_command = list(submit_members_command) if submit_members_command else None
        self.submit_group = submit_group
        if self.submit_group is not None and not safe_component(self.submit_group):
            raise ValueError("submit_group must be a safe group id")
        self._seen = {}

    def _load_state(self):
        if not self.state_path.exists():
            return {}, {}
        data = json.loads(self.state_path.read_text())
        if not isinstance(data, dict):
            raise ValueError("state file is not an object")
        if "files" in data or "pending_refresh" in data:
            files = data.get("files") or {}
            pending = data.get("pending_refresh") or {}
        else:
            files, pending = data, {}
        if not isinstance(files, dict) or not isinstance(pending, dict):
            raise ValueError("state files/pending_refresh are not objects")
        return files, pending

    @contextlib.contextmanager
    def _state_lock(self):
        lock_path = self.state_dir / "state.lock"
        with open(lock_path, "a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def _save_state(self):
        data = {"version": 2, "files": self.state, "pending_refresh": self.pending_refresh}
        with self._state_lock():
            with tempfile.NamedTemporaryFile(prefix=".state-", dir=self.state_dir, delete=False) as handle:
                tmp = pathlib.Path(handle.name)
                handle.write(json.dumps(data, indent=1, sort_keys=True).encode())
                handle.write(b"\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.state_path)

    def _validate_relative(self, relative):
        parts = pathlib.Path(relative).parts
        if not parts or any(not safe_component(part) for part in parts):
            raise ValueError("invalid path component in " + str(relative))
        if str(relative).endswith(".part"):
            raise ValueError("partial file is not publishable")
        return pathlib.Path(*parts)

    def _ensure_target_parents(self, relative):
        current = self.nas_root
        for part in relative.parts[:-1]:
            current = current / part
            try:
                info = os.lstat(current)
            except FileNotFoundError:
                try:
                    os.mkdir(current)
                except FileExistsError:
                    pass
                os.chmod(current, self.dir_mode)
                info = os.lstat(current)
            if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
                raise ValueError("target parent is not a real directory: " + str(current))
        return current / relative.parts[-1]

    def _copy_to_staging(self, source, digest_required=True):
        digest = hashlib.sha256()
        handle = tempfile.NamedTemporaryFile(prefix="publish-", dir=self.staging_root, delete=False)
        tmp_name = handle.name
        try:
            with open(source, "rb") as src:
                while True:
                    block = src.read(1024 * 1024)
                    if not block:
                        break
                    handle.write(block)
                    digest.update(block)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            os.chmod(tmp_name, self.file_mode)
            return pathlib.Path(tmp_name), digest.hexdigest()
        except BaseException:
            try:
                handle.close()
            finally:
                try:
                    os.unlink(tmp_name)
                except FileNotFoundError:
                    pass
            raise

    def _write_result(self, uid, library, relative, status, message):
        try:
            root = self.inbox_root / uid / INBOX_REL / "results"
            base = root / library / relative
            target = base.with_name(base.name + ".json")
            current = root
            try:
                info = os.lstat(current)
            except FileNotFoundError:
                os.mkdir(current)
                os.chmod(current, self.dir_mode)
                info = os.lstat(current)
            if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
                raise ValueError("result root is not a real directory")
            for part in (library, *relative.parts[:-1]):
                current = current / part
                try:
                    info = os.lstat(current)
                except FileNotFoundError:
                    try:
                        os.mkdir(current)
                    except FileExistsError:
                        pass
                    os.chmod(current, self.dir_mode)
                    info = os.lstat(current)
                if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
                    raise ValueError("result parent is not a real directory")
            payload = {"library": library, "path": str(relative), "status": status, "message": message}
            with tempfile.NamedTemporaryFile(prefix="result-", dir=target.parent, delete=False) as handle:
                temp = pathlib.Path(handle.name)
                handle.write((json.dumps(payload, sort_keys=True) + "\n").encode())
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temp, self.file_mode)
            os.replace(temp, target)
            if self.refresh_command:
                self.pending_refresh["result:" + str(target)] = {"at": time.time(), "attempts": 0}
            log("result", uid=uid, library=library, path=str(relative), status=status)
        except Exception as error:
            log("result_error", uid=uid, library=library, error=type(error).__name__)

    def publish(self, uid, library, relative, source):
        relative = self._validate_relative(relative)
        source_path = pathlib.Path(source)
        source_info = os.lstat(source_path)
        if not stat.S_ISREG(source_info.st_mode) or stat.S_ISLNK(source_info.st_mode):
            return "ignored"
        key = uid + "|" + library + "|" + str(relative)
        existing = self.state.get(key)
        identity = file_identity(source_path)
        if existing and existing.get("status") == "published" and existing.get("source") == identity:
            return "already-published"
        if existing and existing.get("status") == "conflict" and (self.nas_root / library / relative).exists() and existing.get("source") == identity:
            return "conflict"
        target = self._ensure_target_parents(pathlib.Path(library) / relative)
        if os.path.lexists(target):
            self.state[key] = {"status": "conflict", "source": identity, "target": str(target),
                               "at": time.time()}
            self._write_result(uid, library, relative, "conflict",
                               "A file with this name already exists; not published; your upload is retained.")
            self._save_state()
            log("conflict", uid=uid, target=str(target))
            return "conflict"
        temp_path, digest = self._copy_to_staging(source_path)
        try:
            if file_identity(source_path) != identity:
                raise ValueError("source changed during copy; publication refused")
            try:
                os.link(temp_path, target, follow_symlinks=False)
            except FileExistsError:
                self.state[key] = {"status": "conflict", "source": identity, "target": str(target),
                                   "at": time.time()}
                self._write_result(uid, library, relative, "conflict",
                                   "A file with this name already exists; not published; your upload is retained.")
                self._save_state()
                log("conflict", uid=uid, target=str(target))
                return "conflict"
            # Verify the linked target is the exact bytes we copied (same inode).
            target_info = os.lstat(target)
            if target_info.st_size != source_info.st_size:
                raise OSError("published target size mismatch")
            self.state[key] = {"status": "published", "source": identity, "target": str(target),
                               "sha256": digest, "at": time.time()}
            self._write_result(uid, library, relative, "published",
                               "Published to the public library.")
            if self.refresh_command:
                self.pending_refresh[str(target)] = {"at": time.time(), "attempts":
                                                     (self.pending_refresh.get(str(target), {}).get("attempts", 0))}
            self._save_state()
            log("published", uid=uid, target=str(target), sha256=digest)
            return "published"
        finally:
            try:
                os.unlink(temp_path)
            except FileNotFoundError:
                pass

    def _authorized_users(self):
        if not self.submit_members_command:
            return self.submit_users
        result = subprocess.run(self.submit_members_command, capture_output=True, text=True,
                                timeout=60, check=False)
        if result.returncode != 0:
            raise RuntimeError("authorized member command failed")
        data = json.loads(result.stdout)
        if self.submit_group:
            if not isinstance(data, dict) or not isinstance(data.get(self.submit_group), list):
                raise RuntimeError("group membership missing from member command")
            users = list(data[self.submit_group])
        elif isinstance(data, dict):
            users = list(data.keys())
        elif isinstance(data, list):
            users = []
            for item in data:
                if isinstance(item, str):
                    users.append(item)
                elif isinstance(item, dict) and isinstance(item.get("uid"), str):
                    users.append(item["uid"])
                else:
                    raise RuntimeError("unrecognized member list entry")
        else:
            raise RuntimeError("unrecognized member list")
        users = [uid for uid in users if safe_component(uid)]
        if not users:
            raise RuntimeError("authorized member list is empty")
        return users

    def _refresh(self):
        if not self.refresh_command or not self.pending_refresh:
            return True
        for target, state in list(self.pending_refresh.items()):
            state["attempts"] = int(state.get("attempts", 0)) + 1
            state["last_attempt_at"] = time.time()
        try:
            result = subprocess.run(self.refresh_command, capture_output=True, text=True,
                                    timeout=self.refresh_timeout, check=False)
        except subprocess.TimeoutExpired:
            self._save_state()
            log("refresh_timeout", pending=len(self.pending_refresh))
            return False
        if result.returncode != 0:
            self._save_state()
            log("refresh_failed", pending=len(self.pending_refresh), returncode=result.returncode,
                stderr=result.stderr.strip()[:200])
            return False
        self.pending_refresh = {}
        self._save_state()
        log("refresh", returncode=0, pending=0)
        return True

    def process(self):
        with _PROCESS_LOCK:
            lock_path = self.state_dir / "process.lock"
            with open(lock_path, "a") as lock_handle:
                fcntl.flock(lock_handle, fcntl.LOCK_EX)
                try:
                    return self._process_locked()
                finally:
                    fcntl.flock(lock_handle, fcntl.LOCK_UN)

    def _process_locked(self):
        # The process lock is acquired before this method: discard state loaded by a possibly
        # long-lived object and take the latest durable state written by another process.
        self.state, self.pending_refresh = self._load_state()
        results = {"published": 0, "conflict": 0, "error": 0, "ignored": 0, "already-published": 0,
                    "refresh_pending": 0, "refresh_failed": 0}
        try:
            users = self._authorized_users()
        except Exception as error:
            users = []
            log("authorized_members_error", error=type(error).__name__)
        for uid in users:
            for library in LIBRARIES:
                root = self.inbox_root / uid / INBOX_REL / library
                if root.is_symlink() or not root.is_dir():
                    continue
                for directory, dirnames, filenames in os.walk(root, followlinks=False):
                    dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                    for filename in filenames:
                        if filename.startswith(".") or filename.endswith(".part"):
                            results["ignored"] += 1
                            continue
                        source = pathlib.Path(directory) / filename
                        try:
                            if stat.S_IFMT(os.lstat(source).st_mode) != stat.S_IFREG:
                                results["ignored"] += 1
                                continue
                            relative = source.relative_to(root)
                            self._validate_relative(relative)
                        except (OSError, ValueError):
                            results["ignored"] += 1
                            continue
                        key = uid + "|" + library + "|" + str(relative)
                        identity = file_identity(source)
                        if self.settle_seconds > 0:
                            previous = self._seen.get(key)
                            if previous != identity or (time.time() - identity["mtime_ns"] / 1e9) < self.settle_seconds:
                                self._seen[key] = identity
                                continue
                        try:
                            outcome = self.publish(uid, library, relative, source)
                        except Exception as error:
                            results["error"] += 1
                            self.state[key] = {"status": "error", "source": identity, "target": str(self.nas_root / library / relative),
                                               "error": type(error).__name__ + ": " + str(error)[:200], "at": time.time()}
                            self._save_state()
                            log("error", uid=uid, path=str(source), error=type(error).__name__)
                            continue
                        results[outcome] = results.get(outcome, 0) + 1
        if self.pending_refresh:
            results["refresh_pending"] = len(self.pending_refresh)
            if not self._refresh():
                results["refresh_failed"] = 1
        return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", help="JSON config with inbox_root/nas_root/staging_root/state_dir/submit_users")
    parser.add_argument("--inbox-root")
    parser.add_argument("--nas-root")
    parser.add_argument("--staging-root")
    parser.add_argument("--state-dir")
    parser.add_argument("--submit-user", action="append")
    parser.add_argument("--submit-members-command", nargs="+")
    parser.add_argument("--submit-group")
    parser.add_argument("--refresh-command", nargs="+")
    parser.add_argument("--refresh-command-json", help="JSON argv list, avoiding --flags in argparse")
    parser.add_argument("--settle-seconds", type=float)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=5)
    args = parser.parse_args()
    try:
        if args.config:
            config = json.loads(pathlib.Path(args.config).read_text())
            required = ["inbox_root", "nas_root", "state_dir"]
            missing = [key for key in required if key not in config]
            if missing:
                raise ValueError("config missing keys: " + ", ".join(missing))
            publisher = Publisher(config["inbox_root"], config["nas_root"],
                                  config.get("staging_root", str(pathlib.Path(config["nas_root"]) / ".lab-library-staging")),
                                  config["state_dir"], config.get("submit_users", []),
                                  config.get("refresh_command"), config.get("settle_seconds", 10),
                                  config.get("refresh_timeout", 300), int(config.get("file_mode", 0o644), 8) if isinstance(config.get("file_mode"), str) else config.get("file_mode", 0o644),
                                  config.get("dir_mode", 0o755),
                                  config.get("submit_members_command"), config.get("submit_group"))
        else:
            required = ["inbox_root", "nas_root", "staging_root", "state_dir"]
            missing = [key for key in required if not getattr(args, key)]
            if missing:
                parser.error("missing arguments: " + ", ".join(missing))
            if not args.submit_user and not args.submit_members_command:
                parser.error("--submit-user or --submit-members-command is required")
            refresh = args.refresh_command and list(args.refresh_command)
            if args.refresh_command_json:
                refresh = json.loads(args.refresh_command_json)
                if not isinstance(refresh, list) or not all(isinstance(x, str) for x in refresh):
                    raise ValueError("refresh-command-json must be a list of strings")
            publisher = Publisher(args.inbox_root, args.nas_root, args.staging_root, args.state_dir,
                                  args.submit_user or [], refresh,
                                  args.settle_seconds if args.settle_seconds is not None else 10,
                                  300, 0o644, 0o755, args.submit_members_command, args.submit_group)
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
        raise SystemExit("configuration refused: " + str(error))
    if args.once:
        print(json.dumps(publisher.process(), sort_keys=True))
        return 0
    while True:
        publisher.process()
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
