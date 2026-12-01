#!/usr/bin/env python3
"""Non-root workspace runtime status (cgroup v2, Home disk, visible GPUs)."""
import argparse, datetime, glob, json, os, pathlib, shutil, signal, subprocess, sys, time

SCHEMA = "workspace_runtime_v1"


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def read_text(path):
    try:
        return pathlib.Path(path).read_text().strip()
    except OSError:
        return None


def parse_cpu_max(root):
    raw = read_text(pathlib.Path(root) / "cpu.max")
    if raw is None:
        return {"status": "unknown", "reason": "cpu.max missing"}
    fields = raw.split()
    if len(fields) != 2 or fields[0] == "max":
        return {"status": "unlimited", "cores": None}
    try:
        quota, period = int(fields[0]), int(fields[1])
    except ValueError:
        return {"status": "unknown", "reason": "invalid cpu.max"}
    if quota <= 0 or period <= 0:
        return {"status": "unlimited", "cores": None}
    return {"status": "fresh", "cores": round(quota / period, 4), "quota_us": quota,
            "period_us": period}


def cpu_usage_usec(root):
    raw = read_text(pathlib.Path(root) / "cpu.stat") or ""
    for line in raw.splitlines():
        if line.startswith("usage_usec "):
            try:
                return int(line.split()[1])
            except (ValueError, IndexError):
                return None
    return None


def read_memory(root):
    current = read_text(pathlib.Path(root) / "memory.current")
    maximum = read_text(pathlib.Path(root) / "memory.max")
    cache = None
    for line in (read_text(pathlib.Path(root) / "memory.stat") or "").splitlines():
        if line.startswith("file "):
            try:
                cache = int(line.split()[1])
            except (ValueError, IndexError):
                cache = None
    result = {"unit": "bytes", "current_bytes": None, "limit_bytes": None,
              "cache_bytes": cache, "status": "unknown",
              "note": "current includes page cache; cache_bytes is the file component"}
    try:
        result["current_bytes"] = int(current) if current is not None else None
    except ValueError:
        result["current_bytes"] = None
    if maximum == "max":
        result["status"] = "unlimited"
    else:
        try:
            result["limit_bytes"] = int(maximum) if maximum is not None else None
            result["status"] = "fresh" if result["current_bytes"] is not None else "unknown"
        except ValueError:
            result["status"] = "unknown"
    return result


def read_disk(home):
    path = pathlib.Path(home).expanduser()
    if not path.exists():
        return {"status": "unknown", "path": str(path), "reason": "Home path does not exist"}
    try:
        stat = os.statvfs(path)
    except OSError as error:
        return {"status": "unknown", "path": str(path), "reason": str(error)}
    return {"status": "fresh", "path": str(path), "unit": "bytes",
            "total_bytes": stat.f_blocks * stat.f_frsize,
            "available_bytes": stat.f_bavail * stat.f_frsize}


def read_gpus(expected, tool="nvidia-smi"):
    devices = sorted(glob.glob("/dev/nvidia[0-9]*"))
    if expected == 0 and not devices and not shutil.which(tool):
        return {"status": "none", "expected": 0, "count": 0, "devices": []}
    if not shutil.which(tool):
        return {"status": "unavailable", "expected": expected, "count": None,
                "reason": "nvidia-smi missing while GPUs expected/visible", "devices": devices}
    try:
        result = subprocess.run([tool, "--query-gpu=uuid,name,memory.total,memory.used,utilization.gpu",
                                 "--format=csv,noheader,nounits"], capture_output=True,
                                text=True, timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"status": "unavailable", "expected": expected, "count": None,
                "reason": str(error)[:120]}
    if result.returncode != 0:
        return {"status": "unavailable", "expected": expected, "count": None,
                "reason": "nvidia-smi failed", "devices": devices}
    rows = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    gpus = []
    for row in rows:
        parts = [part.strip() for part in row.split(",")]
        if len(parts) < 5:
            continue
        gpus.append({"uuid": parts[0], "model": parts[1], "memory_total_mb": parts[2],
                     "memory_used_mb": parts[3], "utilization_pct": parts[4]})
    status = "fresh" if len(gpus) == expected else "mismatch"
    return {"status": status, "expected": expected, "count": len(gpus), "gpus": gpus,
            "devices": devices}


def sample(cgroup_root, home, expected_gpus, interval, gpu_tool):
    cpu = parse_cpu_max(cgroup_root)
    first = cpu_usage_usec(cgroup_root)
    time.sleep(max(interval, 0))
    second = cpu_usage_usec(cgroup_root)
    cpu["usage"] = {"status": "unknown"}
    if isinstance(first, int) and isinstance(second, int) and cpu.get("cores"):
        if second < first:
            cpu["usage"] = {"status": "unknown", "reason": "counter reset/decrease"}
        else:
            elapsed = max(interval, 0.001)
            used = (second - first) / 1_000_000
            cores = used / elapsed
            cpu["usage"] = {"status": "fresh", "vcpu": round(cores, 4),
                            "limit_cores": cpu["cores"],
                            "percent_of_limit": round(cores / cpu["cores"] * 100, 2),
                            "note": "derived from two cpu.stat usage_usec samples"}
    elif isinstance(second, int):
        cpu["usage"] = {"status": "unknown", "reason": "no finite cpu.max limit"}
    return {
        "schema_version": 1,
        "kind": SCHEMA,
        "collected_at": now(),
        "identity": {"owner_id": os.environ.get("CODER_OWNER_ID"),
                     "workspace_id": os.environ.get("CODER_WORKSPACE_ID"),
                     "pod_name": os.environ.get("POD_NAME")},
        "cpu": cpu,
        "memory": read_memory(cgroup_root),
        "gpus": read_gpus(expected_gpus, gpu_tool),
        "disk": read_disk(home),
    }


def render_text(document):
    lines = ["workspace_runtime_v1 collected_at=%s" % document["collected_at"]]
    cpu = document["cpu"]
    lines.append("cpu: limit=%s cores usage=%s" % (cpu.get("cores"), cpu.get("usage")))
    lines.append("memory: %s/%s bytes (%s)" % (document["memory"].get("current_bytes"),
                                               document["memory"].get("limit_bytes"),
                                               document["memory"].get("status")))
    lines.append("gpus: %s count=%s expected=%s" % (document["gpus"].get("status"),
                                                    document["gpus"].get("count"),
                                                    document["gpus"].get("expected")))
    lines.append("disk: %s %s" % (document["disk"].get("status"), document["disk"].get("path")))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cgroup-root", default="/sys/fs/cgroup")
    parser.add_argument("--home", default=os.environ.get("HOME", "/home/dev"))
    parser.add_argument("--expected-gpus", type=int, default=int(os.environ.get("EXPECTED_GPUS", "0")))
    parser.add_argument("--gpu-tool", default=os.environ.get("NVIDIA_SMI", "nvidia-smi"))
    parser.add_argument("--interval", type=float, default=0.5)
    parser.add_argument("--format", choices=("json", "text"), default="json")
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--period", type=float, default=5)
    args = parser.parse_args()
    if not (pathlib.Path(args.cgroup_root) / "cgroup.controllers").exists():
        print(json.dumps({"schema_version": 1, "kind": SCHEMA, "collected_at": now(),
                          "cpu": {"status": "unsupported", "reason": "cgroup v2 not detected"},
                          "memory": {"status": "unsupported"}, "gpus": {"status": "unknown"},
                          "disk": read_disk(args.home)}))
        return 2
    stop = False

    def handler(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, handler)
    signal.signal(signal.SIGINT, handler)
    while True:
        document = sample(args.cgroup_root, args.home, args.expected_gpus, args.interval, args.gpu_tool)
        print(json.dumps(document, sort_keys=True) if args.format == "json" else render_text(document))
        if not args.watch or stop:
            break
        deadline = time.monotonic() + args.period
        while time.monotonic() < deadline and not stop:
            time.sleep(min(0.5, deadline - time.monotonic()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
