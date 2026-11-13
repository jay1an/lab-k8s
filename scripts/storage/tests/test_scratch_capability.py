import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("scratch_capability", BASE / "scratch-capability.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)

REPO = BASE.parents[1]


class CapabilityTests(unittest.TestCase):
    def load(self, document):
        temporary = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        self.addCleanup(Path(temporary.name).unlink)
        json.dump(document, temporary)
        temporary.close()
        return gate.load(temporary.name)

    def test_checked_in_capability_is_disabled(self):
        document = gate.load(REPO / "deploy/storage/scratch/capabilities.json")
        self.assertFalse(document["scratchEnabled"])
        self.assertEqual(document["provider"], "none")
        self.assertFalse(document["nodes"]["lab-t4-01"]["projectQuota"])
        self.assertEqual(document["nodes"]["lab-t4-02"]["projectQuota"], "unknown")

    def test_gate_rejects_unknown_shape_and_enabled_requires_real_fields(self):
        valid = json.loads((REPO / "deploy/storage/scratch/capabilities.json").read_text())
        self.assertEqual(self.load(valid)["version"], 1)
        for key in ("scratchEnabled", "nodes"):
            broken = dict(valid)
            broken[key] = [] if key == "nodes" else "yes"
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.load(broken)
        with self.assertRaises(ValueError):
            self.load({**valid, "extra": 1})


if __name__ == "__main__":
    unittest.main()
