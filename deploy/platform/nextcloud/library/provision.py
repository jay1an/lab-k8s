#!/usr/bin/env python3
"""Preview/apply Nextcloud public mounts and per-student upload-folder initialization.

Default is preview only. --apply requires root. New public mounts are created scoped to a
temporary empty group so there is never an all-users mount; read-only is read back before the
approved group is granted and the temporary group is removed only after the target group is
verified. Existing mounts must have the exact source and approved group and are changed only
after their read-only readback. Rollback verifies recorded IDs/sources before deleting anything.
"""
import argparse, json, os, pathlib, subprocess, sys, time, uuid

LIBRARIES = ("datasets", "models")
OPTIONS = {"readonly": "true", "enable_sharing": "false", "filesystem_check_changes": "1"}


def run(argv):
    return subprocess.run(argv, capture_output=True, text=True, check=False, timeout=120)


def checked(argv, what):
    result = run(argv)
    if result.returncode != 0:
        raise RuntimeError("%s failed (%s): %s" % (what, result.returncode, result.stderr.strip()[-300:]))
    return result


def option_value(item, key):
    for container in ("options", "configuration"):
        value = item.get(container)
        if isinstance(value, dict) and key in value:
            return value[key]
    return None


def truthy(value):
    if isinstance(value, bool):
        return value
    return str(value).lower() in ("1", "true", "yes", "on")


class Provision:
    def __init__(self, config):
        self.config = config
        self.data = pathlib.Path(config["data_root"])
        self.nas = pathlib.Path(config["nas_mount"])
        self.occ = list(config["occ"])
        self.sources = {name: config["sources"][name] for name in LIBRARIES}
        if str(self.nas) == "/" or self.nas.name == "":
            raise ValueError("refusing NAS root mount")
        for name in LIBRARIES:
            expected = self.nas / name
            if pathlib.Path(self.sources[name]) != expected:
                raise ValueError("public mount source must be exactly %s" % expected)
        self.command = list(config["submit_members_command"])
        self.group = config["submit_group"]
        if not self.group:
            raise ValueError("submit_group is required")
        self.state_path = pathlib.Path(config.get("state_file", "/var/lib/lab-library/provision-state.json"))

    def occ_json(self, args):
        result = checked(self.occ + args, "occ " + " ".join(args[:2]))
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError:
            raise RuntimeError("occ returned non-JSON output for " + " ".join(args[:2]))

    def members(self):
        data = json.loads(checked(self.command, "member command").stdout)
        users = data.get(self.group)
        if not isinstance(users, list):
            raise RuntimeError("group membership not found")
        return [uid for uid in users if isinstance(uid, str) and uid and "/" not in uid and uid not in (".", "..")]

    def groups(self):
        data = self.occ_json(["group:list", "--output=json"])
        if not isinstance(data, dict):
            raise RuntimeError("group list is not an object")
        return data

    def mounts(self):
        return self.occ_json(["files_external:list", "--output=json"])

    @staticmethod
    def mount_by_library(mounts):
        by_point = {}
        for item in mounts:
            point = (item.get("mount_point") or item.get("mountPoint") or "").strip("/")
            by_point[point] = item
        return by_point

    @staticmethod
    def _before_options(item):
        if not item:
            return {}
        return {key: option_value(item, key) for key in OPTIONS}

    def plan(self, allowed_created=None):
        allowed_created = allowed_created or {}
        mounts = self.mounts()
        by_point = self.mount_by_library(mounts)
        actions = []
        for name in LIBRARIES:
            source = self.sources[name]
            current = by_point.get(name)
            if current:
                configured = ((current.get("configuration") or {}).get("datadir")
                              or (current.get("backend_config") or {}).get("datadir"))
                if not configured or pathlib.Path(configured) != pathlib.Path(source):
                    raise ValueError("existing mount %s source cannot be verified as %s" % (name, source))
                groups = current.get("applicable_groups") or current.get("applicableGroups") or []
                users = current.get("applicable_users") or current.get("applicableUsers") or []
                temp = allowed_created.get(name)
                permitted = {self.group} | ({temp} if temp else set())
                if users or not groups or not set(groups) <= permitted:
                    raise ValueError("existing mount %s user scope differs from approved group %s" % (name, self.group))
                needs_group = set(groups) != {self.group}
                actions.append({"library": name, "action": "configure", "mount_id": current.get("mount_id"),
                                "source": source, "before_options": self._before_options(current),
                                "needs_group": needs_group, "temp_group": temp, "options": dict(OPTIONS)})
            else:
                actions.append({"library": name, "action": "create", "source": source,
                                "group": self.group, "options": dict(OPTIONS)})
        users = self.members()
        dirs = []
        for uid in users:
            base = self.data / uid / "files" / "Library Uploads"
            for path in (base, base / "datasets", base / "models"):
                text = str(path)
                if text not in dirs:
                    dirs.append(text)
        return {"mounts": actions, "upload_dirs": dirs, "users": users, "preview": True,
                "note": "no files or mounts changed"}

    def _save_state(self, state):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_name(self.state_path.name + ".tmp")
        tmp.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.state_path)

    def _load_or_create_state(self):
        if self.state_path.exists():
            try:
                state = json.loads(self.state_path.read_text())
            except json.JSONDecodeError:
                raise RuntimeError("existing rollback state is not valid JSON")
            if not isinstance(state, dict) or "original" not in state:
                raise RuntimeError("existing state lacks original rollback record")
            if state["original"].get("nas_mount") != str(self.nas) or state["original"].get("group") != self.group:
                raise RuntimeError("existing rollback state belongs to another deployment")
            state.setdefault("temp_groups", [])
            return state
        state = {"version": 1, "original": {"nas_mount": str(self.nas), "group": self.group,
                                             "sources": dict(self.sources)},
                 "created_mounts": [], "changed_options": [], "created_dirs": [],
                 "temp_groups": [], "at": time.time()}
        self._save_state(state)
        return state

    def _verify_mount(self, name, check_sharing=False):
        current = self.mount_by_library(self.mounts()).get(name)
        if not current:
            raise RuntimeError("mount %s missing after apply" % name)
        if not truthy(option_value(current, "readonly")):
            raise RuntimeError("mount %s did not read back as read-only" % name)
        sharing = option_value(current, "enable_sharing")
        if check_sharing and sharing is not None and truthy(sharing):
            raise RuntimeError("mount %s did not read back with sharing disabled" % name)
        return current

    def _verify_groups(self, name, expected_sets):
        current = self.mount_by_library(self.mounts()).get(name)
        if not current:
            raise RuntimeError("mount %s missing after group apply" % name)
        groups = set(current.get("applicable_groups") or current.get("applicableGroups") or [])
        users = current.get("applicable_users") or current.get("applicableUsers") or []
        if users or groups not in expected_sets:
            raise RuntimeError("mount %s group readback differs: %s" % (name, sorted(groups)))
        return current

    def _create_temp_group(self, state, library):
        name = "lab-library-provision-" + uuid.uuid4().hex[:12]
        state["temp_groups"].append({"group": name, "library": library, "created": True})
        self._save_state(state)
        checked(self.occ + ["group:add", name], "create temporary scope group")
        if name not in self.groups():
            raise RuntimeError("temporary scope group missing after create")
        return name

    def _cleanup_temp_group(self, state, name):
        if not name:
            return
        groups = self.groups()
        if name in groups and not groups.get(name):
            checked(self.occ + ["group:delete", name], "delete temporary scope group")
        if name in self.groups():
            raise RuntimeError("temporary scope group still present: " + name)

    def _finish_new_mount(self, state, action, mount_id, temp_group):
        name = action["library"]
        self._verify_mount_groups(name, {temp_group})
        for option in ("readonly", "enable_sharing", "filesystem_check_changes"):
            checked(self.occ + ["files_external:option", str(mount_id), option, action["options"][option]],
                    "option %s on %s" % (option, name))
            if option == "readonly":
                self._verify_mount(name)
        self._verify_mount(name, check_sharing=True)
        if self.group not in self.groups():
            raise RuntimeError("approved group is missing: " + self.group)
        checked(self.occ + ["files_external:applicable", "--add-group", self.group, str(mount_id)],
                "grant approved group on " + name)
        self._verify_mount_groups(name, {temp_group, self.group})
        checked(self.occ + ["files_external:applicable", "--remove-group", temp_group, str(mount_id)],
                "remove temporary group on " + name)
        self._verify_mount_groups(name, {self.group})
        self._cleanup_temp_group(state, temp_group)
        for item in state["created_mounts"]:
            if item.get("library") == name:
                item["temp_group"] = temp_group

    def _finish_existing_group(self, state, action, mount_id):
        name = action["library"]
        temp = action.get("temp_group")
        if action.get("needs_group") or temp:
            if self.group not in self.groups():
                raise RuntimeError("approved group is missing: " + self.group)
            current = self.mount_by_library(self.mounts()).get(name)
            groups = set(current.get("applicable_groups") or []) if current else set()
            if self.group not in groups:
                checked(self.occ + ["files_external:applicable", "--add-group", self.group, str(mount_id)],
                        "grant approved group on " + name)
                self._verify_mount_groups(name, {self.group} | (groups & ({temp} if temp else set())))
            if temp and temp in groups:
                checked(self.occ + ["files_external:applicable", "--remove-group", temp, str(mount_id)],
                        "remove temporary group on " + name)
            self._verify_mount_groups(name, {self.group})
            if temp:
                self._cleanup_temp_group(state, temp)

    def _verify_mount_groups(self, name, expected):
        current = self.mount_by_library(self.mounts()).get(name)
        if not current:
            raise RuntimeError("mount %s missing after apply" % name)
        groups = set(current.get("applicable_groups") or current.get("applicableGroups") or [])
        users = current.get("applicable_users") or current.get("applicableUsers") or []
        if users or groups != expected:
            raise RuntimeError("mount %s group readback differs: %s" % (name, sorted(groups)))
        return current

    def apply(self):
        if os.geteuid() != 0:
            raise SystemExit("--apply requires root")
        state = self._load_or_create_state()
        created_map = {item.get("library"): item.get("temp_group") for item in state.get("created_mounts", [])}
        plan = self.plan(created_map)
        for action in plan["mounts"]:
            name = action["library"]
            if action["action"] == "create":
                if not any(item.get("library") == name for item in state["created_mounts"]):
                    state["created_mounts"].append({"library": name, "mount_id": None, "source": action["source"],
                                                    "temp_group": None})
                    self._save_state(state)
                temp = self._create_temp_group(state, name)
                checked(self.occ + ["files_external:create", name, "local", "null::null",
                                    "--config", "datadir=" + action["source"],
                                    "--applicable-group=" + temp], "create mount " + name)
                current = self.mount_by_library(self.mounts()).get(name)
                mount_id = current.get("mount_id") if current else None
                if mount_id is None:
                    raise RuntimeError("created mount %s has no id" % name)
                for item in state["created_mounts"]:
                    if item.get("library") == name:
                        item["mount_id"] = mount_id
                        item["temp_group"] = temp
                self._save_state(state)
                self._finish_new_mount(state, action, mount_id, temp)
            else:
                mount_id = action["mount_id"]
                record = next((item for item in state["changed_options"] if item.get("mount_id") == mount_id), None)
                if record is None:
                    record = {"mount_id": mount_id, "before": action.get("before_options", {}),
                              "library": name, "source": action["source"]}
                    state["changed_options"].append(record)
                    self._save_state(state)
                checked(self.occ + ["files_external:option", str(mount_id), "readonly", "true"],
                        "readonly on " + name)
                self._verify_mount(name)
                for option in ("enable_sharing", "filesystem_check_changes"):
                    checked(self.occ + ["files_external:option", str(mount_id), option, action["options"][option]],
                            "option %s on %s" % (option, name))
                self._verify_mount(name, check_sharing=True)
                self._finish_existing_group(state, action, mount_id)
        for directory in plan["upload_dirs"]:
            path = pathlib.Path(directory)
            if path.is_symlink():
                raise RuntimeError("upload path is a symlink: " + directory)
            if path.exists():
                if not path.is_dir():
                    raise RuntimeError("upload path is not a directory: " + directory)
                continue
            anchor = path.parent
            while not anchor.exists() and anchor != self.data and anchor.parent != anchor:
                anchor = anchor.parent
            if not anchor.exists():
                raise RuntimeError("upload parent does not exist: " + directory)
            info = anchor.stat()
            path.mkdir(mode=0o750)
            state["created_dirs"].append(str(path))
            self._save_state(state)
            os.chown(path, info.st_uid, info.st_gid)
        for uid in plan["users"]:
            checked(self.occ + ["files:scan", uid], "scan user " + uid)
        state["completed_at"] = time.time()
        self._save_state(state)
        return {"applied": True, "plan": plan, "state_file": str(self.state_path)}

    def rollback(self, state_file):
        if os.geteuid() != 0:
            raise SystemExit("--rollback requires root")
        state = json.loads(pathlib.Path(state_file).read_text())
        if not isinstance(state, dict) or "original" not in state:
            raise RuntimeError("state lacks original rollback record")
        mounts_now = self.mount_by_library(self.mounts())
        by_id = {m.get("mount_id"): m for m in mounts_now.values()}
        # Validate every recorded created mount before deleting anything.
        for item in state.get("created_mounts", []):
            library = item.get("library"); mount_id = item.get("mount_id")
            if mount_id is None:
                raise RuntimeError("created mount %s has no recorded id; refusing rollback" % library)
            if library not in LIBRARIES:
                raise RuntimeError("unknown library in state: %r" % library)
            current = by_id.get(mount_id)
            if current:
                source = ((current.get("configuration") or {}).get("datadir")
                          or (current.get("backend_config") or {}).get("datadir"))
                if (current.get("mount_point") or "").strip("/") != library or source != self.sources[library]:
                    raise RuntimeError("recorded mount %s id=%s no longer matches source/name" % (library, mount_id))
            elif library in mounts_now:
                raise RuntimeError("same-name replacement for %s; refusing to delete" % library)
        removed = []
        for item in state.get("created_mounts", []):
            library = item.get("library"); mount_id = item.get("mount_id")
            if mount_id in by_id:
                checked(self.occ + ["files_external:delete", str(mount_id), "--yes"], "delete mount " + library)
                if mount_id in {m.get("mount_id") for m in self.mounts()}:
                    raise RuntimeError("mount id %s still present after delete" % mount_id)
                if library in self.mount_by_library(self.mounts()):
                    raise RuntimeError("same-name mount appeared after delete: " + library)
                removed.append({"library": library, "mount_id": mount_id})
        # Restore only options on mounts whose recorded ID/name/source still match.
        mounts_now = self.mount_by_library(self.mounts())
        by_id = {m.get("mount_id"): m for m in mounts_now.values()}
        restored = []
        for item in state.get("changed_options", []):
            current = by_id.get(item.get("mount_id"))
            if current is None:
                if item.get("library") in mounts_now:
                    raise RuntimeError("same-name replacement for option rollback")
                continue
            source = ((current.get("configuration") or {}).get("datadir")
                      or (current.get("backend_config") or {}).get("datadir"))
            if (item.get("source") and source != item["source"]) or (item.get("library") and
                                                                      (current.get("mount_point") or "").strip("/") != item["library"]):
                raise RuntimeError("mount changed before option restore")
            for option, value in (item.get("before") or {}).items():
                if value is None:
                    continue
                if isinstance(value, bool):
                    value = "true" if value else "false"
                checked(self.occ + ["files_external:option", str(item["mount_id"]), option, str(value)],
                        "restore option %s" % option)
                current = self.mount_by_library(self.mounts()).get(item.get("library"))
                if current and option_value(current, option) is not None:
                    if truthy(option_value(current, option)) != truthy(value):
                        raise RuntimeError("option %s did not read back after restore" % option)
                restored.append({"mount_id": item["mount_id"], "option": option, "value": value})
        removed_dirs = []
        for directory in reversed(state.get("created_dirs", [])):
            path = pathlib.Path(directory)
            try:
                path.rmdir(); removed_dirs.append(str(path))
            except FileNotFoundError:
                continue
            except OSError:
                pass
        for item in state.get("temp_groups", []):
            group = item.get("group")
            if not group:
                continue
            groups = self.groups()
            if group in groups:
                if groups.get(group):
                    raise RuntimeError("temporary scope group is not empty: " + group)
                checked(self.occ + ["group:delete", group], "delete temporary scope group")
                if group in self.groups():
                    raise RuntimeError("temporary scope group still present: " + group)
        return {"removed_mounts": removed, "restored_options": restored,
                "removed_empty_dirs": removed_dirs,
                "note": "only verified tool-created mounts/options/empty dirs and temporary groups rolled back"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--rollback", metavar="STATE_FILE")
    args = parser.parse_args()
    config = json.loads(pathlib.Path(args.config).read_text())
    provision = Provision(config)
    if args.rollback:
        print(json.dumps(provision.rollback(args.rollback), indent=1)); return 0
    if args.apply:
        print(json.dumps(provision.apply(), indent=1)); return 0
    print(json.dumps(provision.plan(), indent=1)); return 0


if __name__ == "__main__":
    sys.exit(main())
