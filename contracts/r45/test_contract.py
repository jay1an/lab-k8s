import json
import re
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$", re.I)
STATES = {"success", "failed", "no_new_data", "unknown"}

def load(name):
    return json.loads((ROOT / "samples" / name).read_text())

def ts(v):
    if v is None: return True
    try: datetime.fromisoformat(v.replace("Z", "+00:00")); return True
    except ValueError: return False

class Contract(unittest.TestCase):
    def test_request_samples(self):
        for name in ["success.json", "failed.json", "no_new_data.json", "unknown.json"]:
            x = load(name)
            self.assertRegex(x["owner_id"], UUID)
            self.assertIn(x["state"], STATES)
            for k in ("job_name", "pvc_uid", "volume", "observed_at", "reason_code"):
                self.assertIsInstance(x[k], str); self.assertTrue(x[k])
            self.assertIsInstance(x.get("run_id", ""), str)
            if x["state"] == "success": self.assertTrue(x["run_id"])
            self.assertTrue(ts(x["observed_at"])); self.assertTrue(ts(x.get("completed_at")))
            if x["state"] == "success":
                self.assertTrue(x["backup_uid"] and x["backup_name"] and x["completed_at"])
            if x["state"] == "failed": self.assertTrue(x["reason_code"])
            if x["state"] == "no_new_data":
                self.assertIsNone(x.get("completed_at")); self.assertIsNone(x.get("backup_uid"))
    def test_public_settings_has_no_internal_fields(self):
        x = load("settings.json"); s = x["scheduled"]
        self.assertIn(s["state"], STATES); self.assertTrue(ts(s["observed_at"])); self.assertTrue(ts(s["completed_at"]))
        text = json.dumps(x).lower()
        for forbidden in ("pvc_uid", "volume_name", "backup_uid", "job_name", "error_message"):
            self.assertNotIn(forbidden, text)
    def test_snapshot_order(self):
        # A newer success must win over an older failure, regardless of input order.
        obs = [load("failed.json"), load("success.json")]
        def pick(items):
            return sorted(items, key=lambda x: (x["observed_at"], x["run_id"]))[-1]["state"]
        self.assertEqual(pick(obs), "success"); self.assertEqual(pick(list(reversed(obs))), "success")
    def test_unknown_is_not_success(self):
        x = load("unknown.json"); self.assertEqual(x["state"], "unknown")
        self.assertNotEqual(x.get("completed_at") is not None, True)

if __name__ == "__main__": unittest.main()
