"""In-memory Nextcloud CLI for mount and account lifecycle tests."""

import json
import urllib.parse

SCOPED = "OCA\\LabExchangeDav\\Storage\\ExchangeDAV"
NORMAL = "OCA\\Files_External\\Storage\\DAV"


class FakeOcc:
    """Small synthetic OCC surface for mount-binding removal tests."""

    def __init__(self):
        self.mounts = []
        self.scopes = []
        self.writes = []
        self.create_receipt_lost = False
        self.delete_receipt_lost = False
        self.next_id = 100

    def _scope(self, user, host, root):
        parsed = urllib.parse.urlsplit(host)
        return {
            "owner": user, "user": user,
            "host": parsed.netloc + parsed.path,
            "root": "/" + root.strip("/") + "/",
        }

    def __call__(self, args):
        command = args[0]
        if command == "files_external:list":
            return type("R", (), {"stdout": json.dumps(self.mounts), "stderr": ""})()
        if command == "lab_exchange_dav:list":
            return type("R", (), {"stdout": json.dumps(self.scopes), "stderr": ""})()
        if command == "files_external:create":
            name, backend, auth = args[1], args[2], args[3]
            user = None
            config = {}
            for index, value in enumerate(args):
                if value.startswith("--applicable-user="):
                    user = value.split("=", 1)[1]
                if value == "--config":
                    key, val = args[index + 1].split("=", 1)
                    config[key] = val
            self.next_id += 1
            self.mounts.append({
                "mount_id": self.next_id, "mount_point": name,
                "applicable_users": [user], "applicable_groups": [],
                "authentication_type": auth,
                "storage": SCOPED if backend == "lab-exchange-dav" else NORMAL,
                "configuration": config, "options": {},
            })
            self.writes.append(command)
            if self.create_receipt_lost:
                raise RuntimeError("lost create receipt")
            return type("R", (), {"stdout": "", "stderr": ""})()
        if command == "files_external:option":
            mount = next(m for m in self.mounts if str(m["mount_id"]) == str(args[1]))
            mount.setdefault("options", {})[args[2]] = args[3]
            self.writes.append(command)
            return type("R", (), {"stdout": "", "stderr": ""})()
        if command == "files:scan":
            return type("R", (), {"stdout": "", "stderr": ""})()
        if command == "files_external:delete":
            self.mounts = [m for m in self.mounts if str(m["mount_id"]) != str(args[1])]
            self.writes.append(command)
            if self.delete_receipt_lost:
                self.delete_receipt_lost = False
                raise RuntimeError("lost delete receipt")
            return type("R", (), {"stdout": "", "stderr": ""})()
        if command == "lab_exchange_dav:allow":
            values = dict(item.split("=", 1) for item in args[1:])
            entry = self._scope(values["--user"], values["--host-url"], values["--root"])
            if entry not in self.scopes:
                self.scopes.append(entry)
            self.writes.append(command)
            return type("R", (), {"stdout": "", "stderr": ""})()
        if command == "lab_exchange_dav:revoke":
            values = dict(item.split("=", 1) for item in args[1:])
            entry = self._scope(values["--user"], values["--host-url"], values["--root"])
            self.scopes = [scope for scope in self.scopes if scope != entry]
            self.writes.append(command)
            return type("R", (), {"stdout": "", "stderr": ""})()
        raise AssertionError("unexpected OCC command " + repr(args))
