"""Build a checksum-bound static Linux amd64 quota bridge, without downloading tools."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zig", type=Path, help="existing Zig 0.15.2 executable for Mac cross-build")
    parser.add_argument("--output", type=Path, default=ROOT / "target/storage-build")
    args = parser.parse_args()
    if subprocess.check_output(["git", "-C", ROOT, "status", "--porcelain", "--untracked-files=normal"]):
        raise ValueError("clean committed source is required")
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / "target") or output.exists():
        raise ValueError("new build output must stay under ignored target")
    source = ROOT / "scripts/storage/quota-helper.c"
    if args.zig:
        if subprocess.check_output([args.zig, "version"], text=True).strip() != "0.15.2":
            raise ValueError("validated Zig version is 0.15.2")
        command = [str(args.zig), "cc", "-target", "x86_64-linux-musl"]
    else:
        if platform.system() != "Linux" or platform.machine() != "x86_64":
            raise ValueError("native builds require Linux amd64; otherwise supply --zig")
        command = ["cc", "-static"]
    output.mkdir(parents=True, mode=0o700)
    binary = output / "quota-helper"
    subprocess.run([*command, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-o", str(binary), str(source)], check=True)
    content = binary.read_bytes()
    if content[:4] != b"\x7fELF" or content[4:6] != b"\x02\x01" or int.from_bytes(content[18:20], "little") != 62:
        raise ValueError("expected Linux amd64 ELF")
    report = {"revision": subprocess.check_output(["git", "-C", ROOT, "rev-parse", "HEAD"], text=True).strip(),
        "sourceSha256": hashlib.sha256(source.read_bytes()).hexdigest(), "binarySha256": hashlib.sha256(content).hexdigest(),
        "target": "linux/amd64", "runtimeQuotaAcceptance": "not performed", "compiler": command}
    (output / "build.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Static Linux amd64 helper built and checksummed; not executed or deployed.")


if __name__ == "__main__":
    main()
