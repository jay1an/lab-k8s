#!/usr/bin/env python3
"""Validate the Longhorn 1.13 shareManagerNodeSelector semantics (node labels, key:value;...)."""
import json, sys

SELECTOR = "lab.example/role:compute"
NODES = {"lab-t4-01": {"lab.example/role": "compute"},
         "lab-t4-02": {"lab.example/role": "compute"},
         "lab-control-01": {"lab.example/role": "management"}}


def parse(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("empty selector")
    pairs = []
    for item in value.split(";"):
        item = item.strip()
        if not item:
            continue
        if ":" not in item:
            raise ValueError("selector item lacks ':': " + item)
        key, expected = item.split(":", 1)
        if not key or not expected:
            raise ValueError("selector key/value empty: " + item)
        pairs.append((key.strip(), expected.strip()))
    if not pairs:
        raise ValueError("no selector pairs")
    return pairs


def matches(labels, pairs):
    return all(labels.get(key) == expected for key, expected in pairs)


def main():
    pairs = parse(SELECTOR)
    results = {name: {"labels": labels, "matches": matches(labels, pairs)} for name, labels in NODES.items()}
    report = {"selector": SELECTOR, "pairs": pairs, "nodes": results,
              "ok": results["lab-t4-01"]["matches"] and results["lab-t4-02"]["matches"]
                    and not results["lab-control-01"]["matches"]}
    print(json.dumps(report, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
