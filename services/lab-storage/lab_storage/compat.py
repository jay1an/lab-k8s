"""Single-source access to the reviewed storage contract in ``scripts/storage``.

The v1 directory/quota/registry contract already exists and is tested there. The
executor must not grow a second copy of those rules, so it imports that module
instead of re-implementing path handling, quota checks or PV rendering.
"""
import importlib.util
import os
from pathlib import Path
import sys

ROOT = Path(os.environ.get("LAB_STORAGE_REPO", Path(__file__).resolve().parents[3])).resolve()
SCRIPTS = ROOT / "scripts" / "storage"

if not (SCRIPTS / "storage.py").is_file():
    raise RuntimeError("storage contract not found; set LAB_STORAGE_REPO to the reviewed checkout")

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import storage  # noqa: E402  (path is fixed above, single reviewed source)
import nfs_export  # noqa: E402  (reviewed export bridge in the same contract dir)


def portal_storage():
    """Load ``portal-storage.py`` so PV/PVC rendering stays identical to admin tooling."""
    spec = importlib.util.spec_from_file_location("portal_storage", SCRIPTS / "portal-storage.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("portal-storage.py is not loadable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
