"""Durable executor state: immutable identities, idempotent tasks, append-only journal.

State lives in a root-owned directory outside the tenant storage root. Every
write is a private temp file followed by fsync+rename, so a crash leaves either
the previous or the next complete document, never a half-written registry.
"""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import secrets
import stat
import time

from . import model
from .compat import storage

DOCUMENT = {"version", "identity", "users", "tasks", "imported"}


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def empty(identity):
    return {"version": 1, "identity": identity, "users": {}, "tasks": {}, "imported": {}}


class Registry:
    def __init__(self, directory, identity, trusted_uid=0):
        self.dir = Path(directory)
        self.identity = identity
        self.uid = trusted_uid

    # ---- filesystem primitives -------------------------------------------
    def _check_dir(self):
        st = self.dir.lstat()
        if not stat.S_ISDIR(st.st_mode) or stat.S_ISLNK(st.st_mode):
            raise ValueError("executor state directory is not a plain directory")
        if st.st_uid != self.uid or stat.S_IMODE(st.st_mode) & 0o077:
            raise ValueError("executor state directory must be private to the operator")
        st = self.dir.stat()
        if stat.S_IMODE(st.st_mode) & 0o022:
            raise ValueError("executor state directory is writable by another user")

    def _read(self, name):
        try:
            fd = os.open(self.dir / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        with os.fdopen(fd) as stream:
            st = os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid != self.uid or st.st_nlink != 1 or stat.S_IMODE(st.st_mode) != 0o600:
                raise ValueError("untrusted executor state file: " + name)
            return storage.strict_json(stream.read())

    def _write(self, name, value):
        temporary = ".%s-%s" % (name, secrets.token_hex(12))
        fd = os.open(self.dir / temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, "w") as stream:
                json.dump(value, stream, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(self.dir / temporary, self.dir / name)
            directory = os.open(self.dir, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            with contextlib.suppress(FileNotFoundError):
                (self.dir / temporary).unlink()

    # ---- documents --------------------------------------------------------
    def load(self):
        self._check_dir()
        document = self._read("provisioning.json")
        if document is None:
            return empty(self.identity)
        if not isinstance(document, dict) or set(document) != DOCUMENT:
            raise ValueError("executor registry has an unexpected shape")
        if document["version"] != 1 or document["identity"] != self.identity:
            raise ValueError("executor registry belongs to another storage identity")
        if not isinstance(document["users"], dict) or not isinstance(document["tasks"], dict):
            raise ValueError("executor registry has an unexpected shape")
        return document

    def save(self, document):
        self._write("provisioning.json", document)

    @contextlib.contextmanager
    def lock(self):
        """Serialize allocation and provisioning across processes (CLI and service)."""
        self._check_dir()
        fd = os.open(self.dir / "executor.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != self.uid or st.st_nlink != 1 or stat.S_IMODE(st.st_mode) != 0o600:
                raise ValueError("untrusted executor lock")
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def journal(self, event):
        """Append-only audit trail; failures here never hide a provisioning result."""
        fd = os.open(self.dir / "journal.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "a") as stream:
            st = os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid != self.uid or stat.S_IMODE(st.st_mode) != 0o600:
                raise ValueError("untrusted executor journal")
            stream.write(json.dumps({"at": now(), **event}, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    def journal_tail(self, limit=50):
        path = self.dir / "journal.jsonl"
        try:
            lines = path.read_text().splitlines()[-limit:]
        except FileNotFoundError:
            return []
        return [json.loads(line) for line in lines]
