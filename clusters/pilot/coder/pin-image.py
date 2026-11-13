#!/usr/bin/env python3
"""Helm post-renderer: replace the Coder image tag with the pinned amd64 digest.

Helm renders ``repo:tag``; tags are mutable, digests are not. This renderer
accepts only the exact expected tag, rewrites it to
``repo@sha256:<am64 digest>``, and fails if the substitution is not unique.

Usage (as a Helm post-renderer, contract is stdin -> stdout):

    helm template ... --post-renderer ./pin-image.py
"""
import json
from pathlib import Path
import re
import sys


def main():
    lock = json.loads((Path(__file__).with_name("chart.lock.json")).read_text())
    image = lock["image"]
    expected = "%s:%s" % (image["repository"], image["tag"])
    pinned = "%s@%s" % (image["repository"], image["amd64Digest"])
    data = sys.stdin.read()
    pattern = re.compile(r"(image:\s*[\"']?)" + re.escape(expected) + r"([\"']?)")
    matches = pattern.findall(data)
    if len(matches) != 1:
        print("expected exactly one %s image reference, found %d" % (expected, len(matches)), file=sys.stderr)
        return 1
    sys.stdout.write(pattern.sub(lambda match: match.group(1) + pinned + match.group(2), data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
