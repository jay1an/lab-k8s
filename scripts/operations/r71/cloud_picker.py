"""Deploy one reviewed Nextcloud change, retaining the prior application for restore."""
import argparse
import base64
from dataclasses import dataclass
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

OPS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(OPS))
sys.path.insert(0, str(OPS / "r61"))
import header
from header import cloud, require, root
from r71.versions import (CLOUD_MATERIALS, CLOUD_PAPERS, CLOUD_PAPER_API, CLOUD_PAPER_LIB,
                          CLOUD_PAPER_UI, CLOUD_PICKER, CLOUD_PICKER_ORIGINAL)


@dataclass(frozen=True)
class Change:
    before: str
    after: str
    app: str
    paths: frozenset[str]

    @property
    def paper_assets(self):
        return self.app == 'lab_papers' and any(path.endswith(('.js', '.css')) for path in self.paths)


CHANGES = {
    "projects": Change(CLOUD_PAPERS, CLOUD_PICKER, "portal_link", frozenset({
        "css/r71/picker.css", "js/r71/picker.js", "templates/picker.php",
        "lib/Controller/PickerController.php", "lib/Service/ExperimentFolders.php",
    })),
    "picker": Change(header.revision, CLOUD_PICKER_ORIGINAL, "portal_link", frozenset({
        "appinfo/info.xml", "appinfo/routes.php", "css/r71/picker.css", "js/r71/picker.js",
        "templates/picker.php", "lib/Controller/PickerController.php", "lib/Service/ExperimentFolders.php",
    })),
    "papers": Change(CLOUD_PICKER_ORIGINAL, CLOUD_PAPER_UI, "lab_papers", frozenset({
        "css/r46/workspace.css", "js/r46/workspace.js",
    })),
    # Publish the PHP dependencies first. Both sides of a controller rollback
    # must include the traits until Apache has revalidated all cached scripts.
    "paper-files": Change(CLOUD_PAPER_UI, CLOUD_PAPER_LIB, "lab_papers", frozenset({
        "lib/Controller/ExportsPapers.php", "lib/Controller/ManagesMaterials.php",
        "lib/Controller/ReadsPapers.php", "lib/Controller/ReviewsPapers.php",
    })),
    "paper-api": Change(CLOUD_PAPER_LIB, CLOUD_PAPER_API, "lab_papers", frozenset({
        "lib/Controller/ExportsPapers.php", "lib/Controller/ManagesMaterials.php",
        "lib/Controller/ReviewsPapers.php", "lib/Controller/V2Controller.php",
    })),
    "advisees": Change(CLOUD_MATERIALS, CLOUD_PAPERS, "lab_papers", frozenset({
        "lib/Controller/ReadsPapers.php", "lib/Identity/Directory.php",
        "css/r46/workspace.css", "js/r46/workspace.js",
    })),
    "materials": Change(CLOUD_PAPER_API, CLOUD_MATERIALS, "lab_papers", frozenset({
        "css/r46/workspace.css", "js/r46/workspace.js",
    })),
}


def plan(change):
    result = {}
    for name, (prefix, _, _) in cloud.apps.items():
        before = cloud.tree(change.before, prefix)
        after = cloud.tree(change.after, prefix)
        require(before.keys() <= after.keys(), "unexpected app deletion")
        if name == "lab_library":
            old = cloud.tree(cloud.baseline, prefix)
            for key in cloud.legacy_static:
                require(key not in before and key not in after, "unexpected legacy asset conflict")
                before[key] = after[key] = old[key]
        files = {key: base64.b64encode(data).decode() for key, data in after.items() if before.get(key) != data}
        require(files.keys() == (change.paths if name == change.app else set()), "unexpected delta for " + name)
        result[name] = [cloud.digests(before), cloud.digests(after), files]
    require(change.app in result, "unknown app")
    return json.dumps(result).encode()


def check_roles(*, advisees=False, projects=False):
    # Never list a student's files. The QA account and an unbound teacher
    # cover the authorized and unavailable states, including a cold browser.
    sys.path.insert(0, str(root / "scripts/review/r59"))
    from portal import t
    web = t.auth.cloud
    base = web["nc"]
    require(base == "https://cloud.lab.apple1ab.site", "Cloud origin")
    qa = t.w.a
    teacher = next(a for a, _ in web["accounts"]() if a["username"] == "r45-teacher")
    for actor, expected in ((qa, 200), (teacher, 404)):
        def check(session, profile):
            require(profile["id"] == web["pilot"]["mapped"](1, actor["idp_user_id"]), "Cloud user")
            url = base + "/apps/portal_link/"
            link = session.get(url, timeout=12, allow_redirects=False)
            require(link.status_code == 303 and link.headers.get("Location") == "https://coder.lab.apple1ab.site/lab/",
                    "portal link changed")
            page = session.get(url + "pick/project/" + str(uuid.uuid4()), timeout=15, allow_redirects=False)
            require(page.status_code == 200 and 'id="lab-picker"' in page.text, "chooser page HTTP " + str(page.status_code))
            session.headers["requesttoken"] = session.get(base + "/csrftoken", timeout=10).json()["token"]
            if advisees:
                result = session.get(base + "/apps/lab_papers/api/v2/me",
                                     headers={"X-Requested-With": "XMLHttpRequest"},
                                     timeout=15, allow_redirects=False)
                require(result.status_code == 200, "paper profile unavailable")
                body = result.json()["data"]
                if actor is teacher:
                    names = body.get("students")
                    require(body["profile"]["teacher"] and isinstance(names, list) and
                            all(isinstance(name, str) and name for name in names), "teacher roster missing")
                    print("PASS names only for reviewer, count", len(names))
                else:
                    require(body["profile"]["student"] and "students" not in body, "unexpected student roster")
                    print("PASS no student directory for learner")
            if projects:
                require('class="pick-drives"' not in page.text, 'old portal must keep exchange-only responses')
                both = session.get(url + "pick/project/" + str(uuid.uuid4()) + "?drive=projects",
                                   timeout=15, allow_redirects=False)
                require(both.status_code == 200 and ('class="pick-drives"' in both.text) == (expected == 200),
                        'personal drive visibility')
            drives = ("exchange", "projects") if projects else ("exchange",)
            for purpose, drive in ((kind, drive) for kind in ("project", "input") for drive in drives):
                fields = {"purpose": purpose, "path": "", "offset": 0}
                if drive == "projects":
                    fields["drive"] = drive
                res = session.post(url + "pick/list", data=fields,
                                   headers={"X-Requested-With": "XMLHttpRequest"}, timeout=15, allow_redirects=False)
                require(res.status_code == expected, "picker HTTP " + str(res.status_code))
                require("no-store" in res.headers.get("Cache-Control", ""), "picker response cache")
                if expected == 200:
                    data = res.json()
                    require(data["owner"] == actor["coder_user_id"] and isinstance(data["items"], list), "owner mismatch")
                    require(data.get("drive", "exchange") == drive, "wrong drive")
                else:
                    require(res.json() == [], "unexpected list")
            print("PASS original return link and folder picker", actor["username"], expected)
            return True
        require(web["pilot"]["login"](actor, 1, base + "/apps/user_oidc/code", check) is not None, "Cloud login")


def check_dialog(*, preview=False, revision=None):
    # Open an empty form as the QA user. All browser requests are read-only.
    flags = ["--preview"] if preview else ["--assets", "--paper-revision", revision]
    subprocess.run([
        sys.executable, "-IBu", cloud.review / "cloud.py", "--user", "qa",
        "--pages", "add", "--widths", "320", "360", "390", "420", "421", "1360",
        "--strict", "--no-screens", "--label", "r71-paper-check",
        *flags,
    ], cwd=root, check=True, timeout=100)


def main(mode, change):
    require(subprocess.check_output(["kubectl", "config", "current-context"], text=True).strip() == cloud.ctx, "cluster")
    uid = cloud.current()
    payload = plan(change)

    def apply(phase):
        require(cloud.current() == uid, "Cloud Pod changed")
        cloud.apply(phase, payload, revision=change.after)

    def verify():
        apply("verify")
        personal = change == CHANGES["projects"]
        check_roles(advisees=personal or change == CHANGES["advisees"], projects=personal)
        if change.app == "lab_papers" or personal:
            check_dialog(revision=CLOUD_PAPERS if personal else change.after)
        cloud.inventory()
        apply("verify")

    cloud.inventory()
    if mode == "release":
        if change.paper_assets:
            require(all((root / cloud.apps[change.app][0] / path).read_bytes() == base64.b64decode(data)
                        for path, data in json.loads(payload)[change.app][2].items()),
                    "local paper preview differs from the release")
            check_dialog(preview=True)
        apply("stage")
        try:
            apply("switch")
            if any(path.endswith(".php") for path in change.paths):
                # Apache on this installation caches PHP for up to one minute.
                time.sleep(65)
            verify()
        except BaseException:
            apply("restore")
            apply("inspect")
            raise
    elif mode == "verify":
        verify()
    else:
        apply(mode)
    require(cloud.current() == uid, "Cloud Pod changed")
    print("PASS", mode, change.app, "and same running instance")


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("inspect", "stage", "verify", "release", "restore"))
    p.add_argument("--step", choices=CHANGES, default="projects", help="adjacent Cloud application update")
    args = p.parse_args()
    directory = root / "target/r71"
    directory.mkdir(exist_ok=True, parents=True)
    with (directory / "cloud.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_NB | fcntl.LOCK_EX)
        main(args.mode, CHANGES[args.step])
