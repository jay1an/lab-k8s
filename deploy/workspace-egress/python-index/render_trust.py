#!/usr/bin/env python3
"""Render a ConfigMap containing the index CA for one workspace namespace.

The CA is public trust material; private keys and upstream credentials never
enter this ConfigMap. The path/name is intentionally explicit so W1 can inject
it into a fresh workspace without changing the Home or exposing a proxy token.
"""
from __future__ import annotations
import argparse
import json
import pathlib
import uuid


def render(ca_path: str, owner: str, name: str = "lab-python-index-ca") -> dict:
    owner_u = uuid.UUID(owner)
    if not owner_u.int:
        raise ValueError("owner UUID must be non-zero")
    pem = pathlib.Path(ca_path).read_text()
    if "-----BEGIN CERTIFICATE-----" not in pem or "-----END CERTIFICATE-----" not in pem:
        raise ValueError("CA file is not PEM certificate material")
    return {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {
            "name": name,
            "namespace": "coder-u-" + str(owner_u),
            "labels": {"lab.example/python-index-access": "trust"},
        },
        "data": {"ca.crt": pem},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ca", required=True, help="public CA certificate PEM for the index service")
    ap.add_argument("--owner", required=True)
    ap.add_argument("--name", default="lab-python-index-ca")
    args = ap.parse_args(argv)
    try:
        config = render(args.ca, args.owner, args.name)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    print(json.dumps(config, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
