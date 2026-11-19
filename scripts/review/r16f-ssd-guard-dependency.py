#!/usr/bin/env python3
"""Check the actual Terraform plan graph for the SSD guard dependency. Read-only."""
import argparse
import collections
import json
import re
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terraform", required=True)
    parser.add_argument("--workspace", required=True)
    args = parser.parse_args()
    result = subprocess.run([args.terraform, "graph", "-type=plan"], cwd=args.workspace,
                            check=True, capture_output=True, text=True)
    edges = collections.defaultdict(set)
    for start, end in re.findall(r'"([^"\n]+)"\s*->\s*"([^"\n]+)"', result.stdout):
        edges[start].add(end)
    starts = [node for node in edges if "kubernetes_deployment_v1.workspace (expand)" in node]

    def reaches_guard(start):
        todo, seen = [start], set()
        while todo:
            node = todo.pop()
            if "terraform_data.ssd_binding (expand)" in node:
                return True
            if node not in seen:
                seen.add(node)
                todo.extend(edges[node])
        return False

    passed = bool(starts) and all(reaches_guard(node) for node in starts)
    print(json.dumps({"deployment_nodes": starts, "ssd_guard_is_dependency": passed}))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
