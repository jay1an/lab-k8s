#!/usr/bin/env python3
"""Report whether Scratch supply is actually available for the candidate.

The candidate must not advertise Scratch > 0 until a real provisioner with
verified project quotas exists on every worker. This gate reads a reviewed
capability file and fails closed; the W3 template and the Lab API should call it
before accepting a non-zero Scratch request.

    python3 scratch-capability.py --capabilities deploy/storage/scratch/capabilities.json
    python3 scratch-capability.py --capabilities ... --require   # exit 1 unless enabled
"""
import argparse
import json
import sys
from pathlib import Path

REQUIRED = {"version", "scratchEnabled", "reason", "provider", "nodes", "checkedAt", "requirements"}


def load(path):
    document = json.loads(Path(path).read_text())
    if not isinstance(document, dict) or set(document) != REQUIRED or document["version"] != 1:
        raise ValueError("scratch capability file has an unexpected shape")
    if type(document["scratchEnabled"]) is not bool or not isinstance(document["nodes"], dict):
        raise ValueError("scratch capability file has invalid values")
    return document


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--capabilities", required=True)
    parser.add_argument("--require", action="store_true", help="exit non-zero when Scratch is disabled")
    args = parser.parse_args()
    try:
        document = load(args.capabilities)
    except (OSError, ValueError) as error:
        print(json.dumps({"scratchEnabled": False, "error": str(error)}, indent=2))
        return 1
    print(json.dumps(document, indent=2, sort_keys=True))
    if args.require and not document["scratchEnabled"]:
        print("scratch is disabled; a non-zero Scratch request must be rejected", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
