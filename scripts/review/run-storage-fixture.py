#!/usr/bin/env python3
"""Real storage runner with explicit fake Kube/quota, for coordinator tests only."""
import os
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root / "services/lab-storage"), str(root / "services/lab-storage/tests")]
from fakes import FakeKube, FakeQuota, LocalTree, platform_config
from lab_storage import config, model, provisioner, runner

owner = model.canonical_uuid(os.environ["LAB_REVIEW_OWNER_ID"])
cfg = config.validate(platform_config(os.environ["LAB_REVIEW_STORAGE_DIR"]))
cfg["runner"]["endpoint"] = os.environ["LAB_POLICY_INTERNAL_URL"]
Path(cfg["runner"]["tokenFile"]).write_text(os.environ["LAB_POLICY_STORAGE_TOKEN"] + "\n")
os.chmod(cfg["runner"]["tokenFile"], 0o600)
kube = FakeKube()
kube.namespaces[model.namespace_for(owner)] = owner
service = provisioner.Provisioner(cfg, FakeQuota(), LocalTree(), kube, sleep=lambda _: None)
task_runner = runner.Runner(cfg, service, sleep=lambda _: None)
assert task_runner.run_once() == 1, "runner did not receive the queued home task"
assert (task_runner.last_response or {}).get("status") == "READY", task_runner.last_response
print("Real runner reported Home READY; kernel quota and Kubernetes are fakes")
