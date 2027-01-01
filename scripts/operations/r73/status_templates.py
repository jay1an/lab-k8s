"""Trial a monitor-only update to both Coder templates. Only QA workspaces are started."""
import argparse
import fcntl
import functools
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import uuid

OPS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(OPS / 'r71'), str(OPS)]
import workspaces as prior
from r71.cluster_checks import preflight
from release_bundle import require
from r71.rollout_tools import services, templates, trials, TRIAL_ENVIRONMENTS
from r71.versions import R71_TEMPLATES as BASE

ROOT = OPS.parents[1]
FOLDER = ROOT / "target/r73/templates"
SOURCE = "687f46137a3d37ddefabfb637182061daa69e16d"
MONITOR = "scripts/workspace-monitor.py"
LABEL = "r73"
PINS = {
    "lab-cpu-small": "2c249878dc3186b9660abfc804bdf0eab95fa2a6839d62c1c60099fe0c611bde",
    "lab-gpu-t4": "660bebe2191f20bec57cc22584b9877b848dd860a3851aec387b241872d1f865",
}
digest = prior.bundle.digest


def source(rev, name):
    return subprocess.check_output(["git", "show", rev + ":deploy/coder-pilot/workspace/" + name], cwd=ROOT)


def wrapper(tf):
    begin = b"    cat > /tmp/coder-bin/workspace-status <<'WORKSPACE_STATUS_WRAPPER'"
    end = b'    python3 - "$HOME" /tmp/coder-bin'
    require(tf.count(begin) == tf.count(end) == 1, "wrapper boundaries")
    return tf[tf.index(begin):tf.index(end, tf.index(begin))]


def build(name):
    """Retain R71 metadata, credentials policy, image settings, and all unrelated scripts."""
    old = wrapper(source(SOURCE + "^", "main.tf"))
    new = wrapper(source(SOURCE, "main.tf"))
    result = io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(prior.archive(name))) as src, tarfile.open(fileobj=result, mode="w") as dst:
        for path in ("main.tf", MONITOR):
            require(src.getnames().count(path) == 1 and src.getmember(path).isfile(), "missing template input")
        for item in src:
            if not item.isfile():
                dst.addfile(item)
                continue
            body = src.extractfile(item).read()
            if item.name == "main.tf":
                require(wrapper(body) == old, "unexpected original command")
                body = body.replace(old, new)
                fmt = subprocess.run([ROOT.parent / "toolchain/bin/terraform", "fmt", "-no-color", "-"],
                                     input=body, capture_output=True, timeout=20, check=True)
                require(fmt.stdout == body, "unformatted template")
            if item.name == MONITOR:
                require(body == source(SOURCE + "^", MONITOR), "unexpected monitor")
                body = source(SOURCE, MONITOR)
            item.size = len(body)
            dst.addfile(item, io.BytesIO(body))
    return result.getvalue()


@functools.cache
def archive(name):
    data = build(name)
    require(digest(data) == PINS[name], "template archive mismatch")
    return data


def marker(name):
    return FOLDER / (name + "-" + PINS[name][:14] + ".json")


def source_versions():
    return {name: dict(row, new_version=BASE[name]) for name, row in prior.source_versions().items()}


def versions():
    result = {}
    for name in BASE:
        row = json.loads(marker(name).read_text())
        require(row["sha"] == PINS[name] and row["original"] == BASE[name], "not an R73 receipt")
        result[name] = str(uuid.UUID(row["id"]))
    require(len(set(result.values())) == len(BASE) and not set(result.values()) & set(BASE.values()),
            "duplicate version")
    return result


def stage():
    svc = services()
    previous = templates()
    require(prior.versions() == prior.active() == BASE, "unexpected active templates")
    svc.pin.first.owner()
    svc.pin.verify(BASE)
    with previous.maintenance() as admin:
        for name, old in source_versions().items():
            previous.tpl.t.stage(admin, archive(name), old, marker(name), name, "r73-status-", existing_exchange=True)
    require(prior.active() == BASE, "stage changed active versions")
    print("PASS inactive candidates", versions())


def candidate(env):
    registry = templates().r
    name = registry.gpu if env == "gpu" else registry.cpu
    vid = versions()[name]
    return trials().Candidate(vid, BASE[name], prior.bundle.CLI_DIGEST,
                                 FOLDER / f"{env}-{vid}.json", LABEL, exchange=True, extra_check=check_monitor)


def check_monitor(session, env):
    review = ROOT / "scripts/review/r73"
    expected = digest(source(SOURCE, MONITOR) + b"\n")
    # Keep individual PTY commands short. Each must return its own completion marker.
    inputs = f"environment = {env!r}\nMONITOR_DIGEST = {expected!r}\n"
    trials().t.terminal(session, inputs + (review / "monitor.py").read_text())
    print("PASS installed monitor and terminal modes", env)
    if env in ("cpu", "gpu"):
        kernel = (review / "kernel.py").read_text()
        trials().t.terminal(session, f"KERNEL_CHECK = {kernel!r}\n" + (review / "notebook.py").read_text())
        print("PASS notebook commands and kernel idle", env)


def check_receipt(env):
    item = candidate(env)
    receipt = json.loads(item.receipt.read_text())
    require(receipt["vid"] == item.version and receipt["env"] == env and receipt.get("verified")
            and receipt.get("deleted"), "QA trial unfinished " + env)
    if env == "gpu":
        require(receipt.get("revoked") and receipt.get("restored"), "QA GPU lease")


def trial(env, cleanup=False):
    if not cleanup:
        require(prior.active() == BASE, "inactive candidates only")
        if env == "gpu":
            check_receipt("cpu")
            check_receipt("code")
    api = services().tpl.w
    with api.login(api.a) as session:
        session.headers["X-CSRF-Token"] = api.unquote(next(c.value for c in session.cookies if c.name == "csrf_token"))
        trials().run(session, env, cleanup=cleanup, candidate=candidate(env))
    if not cleanup:
        check_receipt(env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build", "stage", "test", "cleanup", "verify"))
    parser.add_argument("env", nargs="?", choices=TRIAL_ENVIRONMENTS)
    args = parser.parse_args()
    if bool(args.env) != (args.action in ("test", "cleanup")):
        parser.error("specify one environment only for test or cleanup")
    os.umask(0o077)
    FOLDER.mkdir(parents=True, exist_ok=True)
    with (services().build.target / "trial.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_NB | fcntl.LOCK_EX)
        if args.action == "cleanup":
            require(prior.k("config", "current-context") == "kubernetes-admin@lab-gpu-cloud", "context")
            return trial(args.env, True)
        for name in BASE:
            print(name, digest(archive(name)))
        if args.action == "build":
            return
        preflight()
        if args.action == "stage":
            stage()
        elif args.action == "test":
            trial(args.env)
        else:
            for env in TRIAL_ENVIRONMENTS:
                check_receipt(env)
            print("PASS three QA trials and cleanup")


if __name__ == "__main__":
    main()
