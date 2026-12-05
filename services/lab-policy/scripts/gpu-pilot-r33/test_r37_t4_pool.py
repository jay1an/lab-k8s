import json, pathlib, subprocess, tempfile, unittest
HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE / "r37_t4_pool.py"
BASE = json.loads((HERE / "r37-t4-pool.example.json").read_text())

def run(cfg):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(cfg, f); path = f.name
    return subprocess.run(["python3", str(SCRIPT), "--config", path, "--mode", "enable"],
                          capture_output=True, text=True)

class T37(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads(json.dumps(BASE))
        self.cfg["template"]["template_id"] = "11111111-1111-4111-8111-111111111111"
        self.cfg["template"]["template_version_id"] = "22222222-2222-4222-8222-222222222222"
    def test_enable_reopen_updates_approval_and_lease(self):
        r = run(self.cfg); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("max_lease_seconds=EXCLUDED.max_lease_seconds", r.stdout)
        self.assertIn("requires_approval_for=EXCLUDED.requires_approval_for", r.stdout)
    def test_zero_template_uuid_rejected(self):
        self.cfg["template"]["template_id"] = "00000000-0000-0000-0000-000000000000"
        r = run(self.cfg); self.assertNotEqual(r.returncode, 0)
        self.assertIn("all-zero UUID", r.stderr)
    def test_zero_version_uuid_rejected(self):
        self.cfg["template"]["template_version_id"] = "00000000-0000-0000-0000-000000000000"
        r = run(self.cfg); self.assertNotEqual(r.returncode, 0)
        self.assertIn("all-zero UUID", r.stderr)

if __name__ == "__main__": unittest.main()
