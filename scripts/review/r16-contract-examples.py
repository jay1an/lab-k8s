#!/usr/bin/env python3
"""Validate the R16 examples against their declared schemas; read-only."""
import argparse
import json
from pathlib import Path

import jsonschema
import yaml


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contracts-root", type=Path, required=True)
    args = parser.parse_args()
    doc = yaml.safe_load((args.contracts_root / "R16-SSD.openapi.yaml").read_text())
    examples = json.loads((args.contracts_root / "R16-SSD.example.json").read_text())
    failures = []
    for key, name in (
        ("me_ssd", "SSDSpace"),
        ("sync_settings", "SSDSyncSettings"),
        ("sync_task", "SSDSyncTask"),
        ("admin_desired", "SSDDesiredInput"),
    ):
        schema = {"$ref": "#/components/schemas/" + name, "components": doc["components"]}
        errors = list(jsonschema.Draft202012Validator(schema).iter_errors(examples[key]))
        print(key + ": " + ("FAIL" if errors else "PASS"))
        for error in errors:
            failures.append({"example": key, "path": list(error.path), "message": error.message})
    print(json.dumps({"failures": failures}, ensure_ascii=False))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
