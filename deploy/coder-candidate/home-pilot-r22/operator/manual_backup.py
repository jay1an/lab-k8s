#!/usr/bin/env python3
"""Request a backup as the real owner and verify the actual NAS completion."""
import contextlib
from datetime import datetime
import json
import time
from urllib.parse import urlsplit, parse_qs

from common import BUNDLE, browser_for, save, kubeops
from cpu_trial import STATE


def main():
    state = json.loads(STATE.read_text())
    if not state.get("shared_io"):
        raise ValueError("the actual trial files must exist before requesting a backup")
    accounts = {a["username"]: a for a in json.loads((BUNDLE / "private/accounts.json").read_text())["accounts"]}
    row = state["workspaces"]["r22-home-a1"]
    with contextlib.ExitStack() as stack:
        a = stack.enter_context(browser_for(accounts["r22a"]))
        b = stack.enter_context(browser_for(accounts["r22b"]))
        before = a.api("GET", "/api/v2/lab/platform/me/home/backup-settings")
        request_path = BUNDLE / "evidence/real-owner-manual-backup-request.json"
        if request_path.exists():
            request = json.loads(request_path.read_text())
        else:
            request = a.api("POST", "/api/v2/lab/platform/me/home/backups", {}, expected=(202,))
            save("real-owner-manual-backup-request", request)
        backup_id = request["backup_id"]
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            listing = a.api("GET", "/api/v2/lab/platform/me/home/backups")
            save("real-owner-manual-backup-latest", listing)
            current = next(x for x in listing["items"] if x["backup_id"] == backup_id)
            if current["status"] == "FAILED":
                after = a.api("GET", "/api/v2/lab/platform/me/home/backup-settings")
                save("real-owner-backup-failure", {"backup": current,
                    "last_success_unchanged": before["last_success_at"] == after["last_success_at"]})
                raise RuntimeError("manual backup failed; retain its actual error evidence")
            if current["status"] == "READY":
                break
            time.sleep(3)
        else:
            raise TimeoutError("manual backup is not complete; retain the request and volume")
        snapshot = kubeops.get("snapshots.longhorn.io", "home-snap-" + backup_id, "longhorn-system")
        backup = kubeops.get("backups.longhorn.io", "home-backup-" + backup_id, "longhorn-system")
        pvc = kubeops.get("pvc", row["home_claim"], row["namespace"])
        volume = pvc["spec"]["volumeName"]
        status = backup["status"]
        url = urlsplit(status["url"])
        settings = a.api("GET", "/api/v2/lab/platform/me/home/backup-settings")
        if (not snapshot["status"]["readyToUse"] or snapshot["spec"]["volume"] != volume
                or status["state"] != "Completed" or status["progress"] != 100
                or url.scheme != "nfs" or url.hostname != "192.168.1.201"
                or url.path.rstrip("/") != "/nas/longhorn-backup"
                or parse_qs(url.query).get("volume") != [volume]):
            raise ValueError("public success lacks the expected real NAS/volume backup evidence")
        actual = datetime.fromisoformat(status["backupCreatedAt"].replace("Z", "+00:00"))
        reported = datetime.fromisoformat(settings["last_success_at"].replace("Z", "+00:00"))
        if abs((actual - reported).total_seconds()) >= 1:
            raise ValueError("Portal backup success time differs from the actual NAS backup")
        other = b.api("GET", "/api/v2/lab/platform/me/home/backups")
        if any(x["backup_id"] == backup_id for x in other["items"]):
            raise ValueError("another user can see this backup")
        save("real-owner-manual-backup-complete", {"owner": row["owner"], "backup": current,
            "snapshot_ready": True, "volume": volume, "nas_status": status,
            "portal_last_success_at": settings["last_success_at"], "b_cannot_list_a_backup": True})
        print("real owner manual backup Completed on NAS; success time and B isolation passed", flush=True)


if __name__ == "__main__":
    main()
