#!/usr/bin/env python3
"""Offline-testable scheduler entry. Disabled unless the deployment sets the enable flag."""
import json, os, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
try:
    from exchange_longhorn import execution, stop_evidence
except ImportError:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    import execution, stop_evidence

def main():
    if os.environ.get("LAB_EXCHANGE_BACKUP_ENABLED") != "true":
        print(json.dumps({"executed": False, "reason": "LAB_EXCHANGE_BACKUP_ENABLED is not true"})); return 3
    # The coordinator must provide mounted state evidence, binding and restricted key file paths.
    required = ["LAB_EXCHANGE_BINDING", "LAB_EXCHANGE_VOLUME_ROOT", "LAB_EXCHANGE_BACKUP_ROOT",
                "LAB_EXCHANGE_KEY_FILE", "LAB_EXCHANGE_STATE_FILE", "LAB_EXCHANGE_ANCHOR_FILE"]
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        print(json.dumps({"executed": False, "missing": missing})); return 2
    try:
        result = execution.backup_once(json.loads(pathlib.Path(os.environ["LAB_EXCHANGE_BINDING"]).read_text()),
            pathlib.Path(os.environ["LAB_EXCHANGE_VOLUME_ROOT"]), None,
            os.environ["LAB_EXCHANGE_BACKUP_ROOT"], os.environ["LAB_EXCHANGE_KEY_FILE"],
            json.loads(pathlib.Path(os.environ["LAB_EXCHANGE_STATE_FILE"]).read_text()), enabled=True,
            anchor=json.loads(pathlib.Path(os.environ["LAB_EXCHANGE_ANCHOR_FILE"]).read_text()))
        print(json.dumps(result)); return 0
    except stop_evidence.StopEvidenceError as exc:
        print(json.dumps({"executed": False, "status": "skipped", "alert": True, "reason": str(exc)[:300]})); return 4
    except Exception as exc:
        print(json.dumps({"executed": False, "status": "error", "alert": True, "error": str(exc)[:300]})); return 1
if __name__ == "__main__": sys.exit(main())
