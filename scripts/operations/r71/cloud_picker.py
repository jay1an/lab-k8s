"""Narrow update of portal_link. Run inspect before release and verify afterwards."""
import argparse
import base64
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

OPS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(OPS / "r61"))
import header
from header import cloud, require, root

REVISION = '1da2813e03c03cd0555ae26ee4d577e044aa556a'
DELTA = {
    "appinfo/info.xml", "appinfo/routes.php", "css/r71/picker.css", "js/r71/picker.js",
    "templates/picker.php", "lib/Controller/PickerController.php", "lib/Service/ExperimentFolders.php",
}


def plan():
    result = {}
    for name, (prefix, _, _) in cloud.apps.items():
        before = cloud.tree(header.revision, prefix)
        after = cloud.tree(REVISION, prefix)
        require(before.keys() <= after.keys(), "unexpected app deletion")
        if name == "lab_library":
            old = cloud.tree(cloud.baseline, prefix)
            for key in cloud.legacy_static:
                before[key] = after[key] = old[key]
        files = {key: base64.b64encode(data).decode() for key, data in after.items() if before.get(key) != data}
        require(files.keys() == (DELTA if name == "portal_link" else set()), "unexpected delta for " + name)
        result[name] = [cloud.digests(before), cloud.digests(after), files]
    return json.dumps(result).encode()


def check_roles():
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
            for purpose in ("project", "input"):
                res = session.post(url + "pick/list", data={"purpose": purpose, "path": "", "offset": 0},
                                   headers={"X-Requested-With": "XMLHttpRequest"}, timeout=15, allow_redirects=False)
                require(res.status_code == expected, "picker HTTP " + str(res.status_code))
                require("no-store" in res.headers.get("Cache-Control", ""), "picker response cache")
                if expected == 200:
                    data = res.json()
                    require(data["owner"] == actor["coder_user_id"] and isinstance(data["items"], list), "owner mismatch")
                else:
                    require(res.json() == [], "unexpected list")
            print("PASS original return link and folder picker", actor["username"], expected)
            return True
        require(web["pilot"]["login"](actor, 1, base + "/apps/user_oidc/code", check) is not None, "Cloud login")


def main(mode):
    require(subprocess.check_output(["kubectl", "config", "current-context"], text=True).strip() == cloud.ctx, "cluster")
    uid = cloud.current()
    payload = plan()

    def apply(phase):
        require(cloud.current() == uid, "Cloud Pod changed")
        cloud.apply(phase, payload, revision=REVISION)

    cloud.inventory()
    if mode == "release":
        apply("stage")
        try:
            apply("switch")
            apply("verify")
            # Apache on this installation caches PHP for up to one minute.
            time.sleep(65)
            check_roles()
            cloud.inventory()
            apply("verify")
        except BaseException:
            apply("restore")
            raise
    else:
        apply(mode)
        if mode == "verify":
            check_roles()
    require(cloud.current() == uid, "Cloud Pod changed")
    print("PASS", mode, "Cloud picker, previous apps and same running instance")


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("inspect", "stage", "verify", "release", "restore"))
    args = p.parse_args()
    directory = root / "target/r71"
    directory.mkdir(exist_ok=True, parents=True)
    with (directory / "cloud.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_NB | fcntl.LOCK_EX)
        main(args.mode)
