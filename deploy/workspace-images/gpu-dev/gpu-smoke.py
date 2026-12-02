#!/usr/bin/env python3
"""T4 GPU smoke: allocated cards, torch CUDA and a synchronized small tensor add."""
import argparse, json, shutil, subprocess, sys

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-gpus", type=int, default=None)
    parser.add_argument("--tool", default="nvidia-smi")
    args = parser.parse_args()
    result = {"status": "unavailable", "gpus": [], "torch": None, "compute": None}
    if not shutil.which(args.tool):
        result["reason"] = "nvidia-smi missing"
        print(json.dumps(result)); return 2
    try:
        listing = subprocess.run([args.tool, "--query-gpu=uuid,name,memory.total",
                                  "--format=csv,noheader,nounits"], capture_output=True,
                                 text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        result["reason"] = str(error)[:120]; print(json.dumps(result)); return 2
    if listing.returncode != 0:
        result["reason"] = "nvidia-smi failed"; print(json.dumps(result)); return 2
    rows = [line.strip() for line in listing.stdout.splitlines() if line.strip()]
    result["gpus"] = [{"uuid": row.split(",")[0].strip(), "model": row.split(",")[1].strip()}
                      for row in rows if len(row.split(",")) >= 2]
    try:
        import torch
    except Exception as error:  # noqa: BLE001
        result.update(status="error", reason="torch import: " + str(error)[:120])
        print(json.dumps(result)); return 1
    result["torch"] = {"version": torch.__version__, "cuda_version": torch.version.cuda,
                       "cuda_available": torch.cuda.is_available(),
                       "device_count": torch.cuda.device_count() if torch.cuda.is_available() else 0}
    if not torch.cuda.is_available():
        result["reason"] = "no CUDA device visible"
        print(json.dumps(result)); return 2
    if args.expected_gpus is not None and torch.cuda.device_count() != args.expected_gpus:
        result.update(status="mismatch", reason="device count mismatch")
        print(json.dumps(result)); return 1
    try:
        tensor = torch.tensor([1.0, 2.0], device="cuda", dtype=torch.float32)
        value = (tensor + tensor).sum().item()   # .item() synchronizes
        result["compute"] = {"expression": "(x+x).sum()", "value": value}
    except Exception as error:  # noqa: BLE001
        result.update(status="error", reason="cuda compute: " + str(error)[:120])
        print(json.dumps(result)); return 1
    result["status"] = "pass"
    print(json.dumps(result)); return 0

if __name__ == "__main__":
    sys.exit(main())
