"""Run from the corresponding worker checkout with python3 -B .../cloud-regression.py W1 or W2."""
import shutil
import stat
import sys
from pathlib import Path


def library():
    sys.path.insert(0, str(Path.cwd() / "deploy/platform/nextcloud/library"))
    from test_publisher import Fixture
    f = Fixture()
    try:
        f.put("u1", "datasets", "item", b"done")
        marker = f.root / "attempts"
        hook = [sys.executable, "-c", """
from pathlib import Path
import sys
p = Path(sys.argv[1])
p.write_text((p.read_text() if p.exists() else '') + 'x')
sys.exit(int(len(p.read_text()) == 1))
""", str(marker)]
        worker = f.make_publisher(["u1"], refresh_command=hook)
        worker.process()
        f.make_publisher(["u1"], refresh_command=hook).process()
        target = f.nas / "datasets/item"
        mode = stat.S_IMODE(target.stat().st_mode)
        print("file mode", oct(mode), "refresh attempts", len(marker.read_text()))
        assert target.read_bytes() == b"done"
        assert marker.read_text() == "xx", "failed refresh lost across restart"
    finally:
        shutil.rmtree(f.root)


def thesis():
    sys.path.insert(0, str(Path.cwd() / "deploy/coder-candidate/r45/thesis"))
    from test_workflow import T
    case = T()
    case.setUp()
    try:
        def submit(name):
            return case.req("PUT", "/dav/theses/student-1/" + name, "s1", b"paper")[0]

        def archive():
            return case.req("POST", "/teacher/student-1/archive", "teacher")[0]

        assert submit("a.pdf") == 201 and archive() in (200, 202)
        root = case.data / "archive-receive/student-1"
        before = {p.name: p.read_bytes() for p in root.iterdir()}
        put = submit("b.pdf")
        result = archive()
        after = {p.name: p.read_bytes() for p in root.iterdir()}
        print("second PUT", put, "archive", result, "new files in first batch", sorted(after.keys() - before.keys()))
        assert before == after, "previously queued archive batch changed"
    finally:
        case.tearDown()
        case.p.stdout.close()


if __name__ == "__main__":
    {"W1": library, "W2": thesis}[sys.argv[1]]()
