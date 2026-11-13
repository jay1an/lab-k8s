import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
spec = importlib.util.spec_from_file_location("nfs_export", BASE / "nfs_export.py")
nfs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nfs)

HOME = "/data/lab-storage/users/585608cacffb4ccda426cec3c4d5dd6e/home"
ENTRY = {"path": HOME, "clients": ["10.0.0.213/32", "10.0.0.110/32"], "readOnly": False}


class FakeRunner:
    def __init__(self, table=""):
        self.table = table
        self.calls = []

    def __call__(self, argv):
        self.calls.append(argv)
        if argv[1] == "-v":
            return self.table
        return ""


def table(extra=""):
    return "%s\t10.0.0.213/32(rw,sync,root_squash,subtree_check,sec=sys) 10.0.0.110/32(rw,sync,root_squash,subtree_check,sec=sys)\n%s" % (HOME, extra)


class RenderTests(unittest.TestCase):
    def test_managed_fragment_is_deterministic_and_rw(self):
        content = nfs.render([ENTRY])
        self.assertIn(nfs.BEGIN, content)
        self.assertIn(nfs.END, content)
        self.assertIn(HOME + " 10.0.0.213/32(rw,sync,root_squash,subtree_check,sec=sys)", content)
        self.assertEqual(content, nfs.render([ENTRY]))
        self.assertNotIn("no_root_squash", content)

    def test_read_only_and_bad_clients_are_rejected(self):
        read_only = nfs.render([{**ENTRY, "readOnly": True}])
        self.assertIn("(ro,all_squash,anonuid=65534,anongid=65534,sync,root_squash,subtree_check,sec=sys)", read_only)
        with self.assertRaises(nfs.ExportError):
            nfs.render([{**ENTRY, "clients": ["0.0.0.0/0"]}])
        with self.assertRaises(nfs.ExportError):
            nfs.render([{**ENTRY, "path": "/data/../etc"}])

    def test_managed_file_must_not_be_etc_exports(self):
        with self.assertRaises(nfs.ExportError):
            nfs.check_location("/etc/exports")
        with self.assertRaises(nfs.ExportError):
            nfs.check_location("/etc/exports.d/../../exports")
        self.assertEqual(nfs.check_location("/etc/exports.d/lab-storage.exports").name, "lab-storage.exports")


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "exports.d" / "lab-storage.exports"
        self.path.parent.mkdir()

    def test_plan_writes_nothing(self):
        runner = FakeRunner(table())
        report = nfs.ExportManager(self.path, execute=False, runner=runner).plan([ENTRY])
        self.assertEqual(report["mode"], "plan")
        self.assertTrue(report["changed"])
        self.assertFalse(self.path.exists())
        self.assertEqual(runner.calls, [])

    def test_apply_writes_fragment_reloads_and_verifies(self):
        runner = FakeRunner(table())
        report = nfs.ExportManager(self.path, execute=True, runner=runner).ensure([ENTRY])
        self.assertEqual(report["state"], "READY", report)
        self.assertTrue(self.path.is_file())
        self.assertIn(HOME, self.path.read_text())
        self.assertEqual(runner.calls[0], ["exportfs", "-ra"])
        self.assertEqual(runner.calls[-1], ["exportfs", "-v"])

    def test_reapply_is_idempotent_and_does_not_reload(self):
        runner = FakeRunner(table())
        manager = nfs.ExportManager(self.path, execute=True, runner=runner)
        manager.ensure([ENTRY])
        runner.calls.clear()
        report = manager.ensure([ENTRY])
        self.assertFalse(report["changed"])
        self.assertEqual(runner.calls, [["exportfs", "-v"]])

    def test_unmanaged_existing_file_is_not_touched(self):
        self.path.write_text("/etc/passwd *(rw,no_root_squash)\n")
        with self.assertRaises(nfs.ExportError):
            nfs.ExportManager(self.path, execute=True, runner=FakeRunner(table())).ensure([ENTRY])
        self.assertEqual(self.path.read_text(), "/etc/passwd *(rw,no_root_squash)\n")

    def test_verify_reports_missing_client_and_options(self):
        one_client = "%s\t10.0.0.213/32(rw,sync,root_squash)\n" % HOME
        report = nfs.verify_table([ENTRY], one_client)
        self.assertFalse(report["ok"])
        self.assertTrue(any("10.0.0.110/32" in problem for problem in report["problems"]))
        self.assertTrue(any("options differ" in problem for problem in report["problems"]))


if __name__ == "__main__":
    unittest.main()
