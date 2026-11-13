"""Apply the lab policy bridge to a clean Coder v2.38.7 checkout.

Separate from cluster-dashboard/integrate.py on purpose: the central builder
wires this overlay in after review, so two workers never edit one integration
file.

Usage:
    python3 apply.py CHECKOUT
    python3 apply.py --check CHECKOUT
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"

ADMIT_ANCHOR = "\terr = b.checkRunningBuild()\n\tif err != nil {\n\t\treturn nil, nil, nil, err\n\t}\n"
ADMIT_INSERT = ADMIT_ANCHOR + (
    "\t// Lab policy admission: reserve capacity inside the same transaction that\n"
    "\t// creates the build, using the parameters Coder will actually apply.\n"
    "\tif err := b.admitWithPolicy(); err != nil {\n"
    "\t\treturn nil, nil, nil, err\n"
    "\t}\n"
)

COMPLETE_ANCHOR = (
    "\tb.recordBuildMetrics(provisionerJob, nil)\n"
    "\treturn workspaceBuild, provisionerJob, provisionerDaemons, nil\n"
)
COMPLETE_INSERT = (
    "\t// Promote the reservation to usage and record the trusted binding.\n"
    "\t// Failures are reconciled by the reservation sweeper.\n"
    "\tb.completePolicy(workspaceBuild)\n"
) + COMPLETE_ANCHOR

ROUTE_ANCHOR = '\t\tr.Get("/buildinfo", buildInfoHandler(buildInfo))\n'
ROUTE_INSERT = (
    "\t\t// Lab platform API: same origin and same Coder session as the rest\n"
    "\t\t// of the deployment. The bridge signs the verified subject.\n"
    "\t\tif labPolicyConfig, policyErr := labpolicy.NewFromEnv(); policyErr != nil {\n"
    "\t\t\tpanic(policyErr)\n"
    "\t\t} else if labPolicyConfig != nil {\n"
    "\t\t\tlabPolicyGate := labpolicy.Install(labPolicyConfig)\n"
    "\t\t\tr.With(apiKeyMiddleware, httpmw.NoStore).Mount(\"/lab/platform\", labpolicy.Handler(api, labPolicyGate))\n"
    "\t\t}\n"
) + ROUTE_ANCHOR

IMPORT_ANCHOR = '\t"github.com/coder/coder/v2/coderd/httpmw"\n'
IMPORT_INSERT = IMPORT_ANCHOR + '\t"github.com/coder/coder/v2/coderd/labpolicy"\n'


def fail(msg: str) -> None:
    print(f"policy-bridge: {msg}", file=sys.stderr)
    raise SystemExit(1)


def insert_once(text: str, anchor: str, replacement: str, name: str, check: bool) -> str:
    """Replace a unique anchor, keeping the anchor inside the replacement."""
    if anchor not in replacement:
        fail(f"internal error: {name} replacement would drop its anchor")
    count = text.count(anchor)
    if count == 0:
        fail(f"anchor not found in {name}; the checkout is not the pinned v2.38.7 tree")
    if count > 1:
        fail(f"anchor found {count} times in {name}; refusing to guess")
    if replacement in text:
        print(f"policy-bridge: {name} already patched")
        return text
    if check:
        print(f"policy-bridge: {name} would be patched")
        return text
    return text.replace(anchor, replacement, 1)


def copy_tree(root: Path, check: bool) -> None:
    targets = [
        (SRC / "labpolicy", root / "coderd" / "labpolicy"),
        (SRC / "wsbuilder" / "labpolicy.go", root / "coderd" / "wsbuilder" / "labpolicy.go"),
    ]
    for source, dest in targets:
        if dest.exists():
            print(f"policy-bridge: {dest.relative_to(root)} already present")
            continue
        if check:
            print(f"policy-bridge: would copy {dest.relative_to(root)}")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, dest)
        else:
            shutil.copyfile(source, dest)
        print(f"policy-bridge: copied {dest.relative_to(root)}")


def apply(root: Path, check: bool) -> None:
    if not (root / "coderd" / "coderd.go").exists():
        fail(f"{root} does not look like a Coder checkout")
    copy_tree(root, check)

    ws = root / "coderd" / "wsbuilder" / "wsbuilder.go"
    text = ws.read_text()
    text = insert_once(text, ADMIT_ANCHOR, ADMIT_INSERT, "wsbuilder.go (admit)", check)
    text = insert_once(text, COMPLETE_ANCHOR, COMPLETE_INSERT, "wsbuilder.go (complete)", check)
    if not check:
        ws.write_text(text)

    coderd = root / "coderd" / "coderd.go"
    text = coderd.read_text()
    text = insert_once(text, ROUTE_ANCHOR, ROUTE_INSERT, "coderd.go (routes)", check)
    text = insert_once(text, IMPORT_ANCHOR, IMPORT_INSERT, "coderd.go (import)", check)
    if not check:
        coderd.write_text(text)

    print("policy-bridge: check complete" if check else "policy-bridge: done")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("checkout", type=Path)
    args = parser.parse_args()
    apply(args.checkout.resolve(), args.check)
