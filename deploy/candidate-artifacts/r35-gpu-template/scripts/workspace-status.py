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
    if not fields:
        return {"status": "unknown", "reason": "empty cpu.max"}
    if fields[0] == "max":
        return {"status": "unlimited", "limit_vcpu": None}
    if len(fields) != 2 or len(fields) > 2:
        return {"status": "unknown", "reason": "malformed cpu.max"}
    try:
        quota, period = int(fields[0]), int(fields[1])
    except ValueError:
        return {"status": "unknown", "reason": "malformed cpu.max"}
    if quota <= 0 or period <= 0:
        return {"status": "unknown", "reason": "invalid cpu.max values"}
    return {"status": "fresh", "limit_vcpu": round(quota / period, 4),
            "quota_us": quota, "period_us": period}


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
    result = {"status": "unknown", "limit_bytes": None, "used_bytes": None,
              "includes_cache": True, "cache_bytes": cache}
    try:
        result["used_bytes"] = int(current) if current is not None else None
    except ValueError:
        result["used_bytes"] = None
    if maximum == "max":
        result["status"] = "unlimited"
        result["limit_bytes"] = None
    else:
        try:
            result["limit_bytes"] = int(maximum) if maximum is not None else None
            result["status"] = "fresh" if result["used_bytes"] is not None else "unknown"
        except ValueError:
            result["status"] = "unknown"
    return result


def read_disk(home, volume=None):
    path = pathlib.Path(home).expanduser()
    volume = volume or os.environ.get("WORKSPACE_HOME_VOLUME")
    if not path.exists():
        return {"status": "unknown", "path": str(path), "volume": volume,
                "total_bytes": None, "used_bytes": None, "available_bytes": None,
                "reason": "Home path does not exist"}
    try:
        stat = os.statvfs(path)
    except OSError as error:
        return {"status": "unknown", "path": str(path), "volume": volume,
                "total_bytes": None, "used_bytes": None, "available_bytes": None,
                "reason": str(error)[:120]}
    total = stat.f_blocks * stat.f_frsize
    available = stat.f_bavail * stat.f_frsize
    return {"status": "fresh", "path": str(path), "volume": volume,
            "total_bytes": total, "used_bytes": total - available,
            "available_bytes": available}


def _number(value):
    value = (value or "").strip()
    if value in ("", "N/A", "NA", "[N/A]", "Unknown"):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def read_gpus(expected, tool="nvidia-smi", timeout=4.0):
    devices = sorted(glob.glob("/dev/nvidia[0-9]*"))
    if expected == 0 and not devices and not shutil.which(tool):
        return "none", []
    if not shutil.which(tool):
        return "unavailable", []
    try:
        result = subprocess.run([tool, "--query-gpu=uuid,name,memory.total,memory.used,utilization.gpu",
                                 "--format=csv,noheader,nounits"], capture_output=True,
                                text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return "unavailable", []
    if result.returncode != 0:
        return "unavailable", []
    gpus = []
    for row in result.stdout.splitlines():
        if not row.strip():
            continue
        parts = [part.strip() for part in row.split(",")]
        if len(parts) < 5:
            continue
        total = _number(parts[2]); used = _number(parts[3]); percent = _number(parts[4])
        gpus.append({
            "status": "fresh" if None not in (total, used, percent) else "unknown",
            "uuid": parts[0] if parts[0] not in ("N/A", "") else None,
            "model": parts[1] if parts[1] not in ("N/A", "") else None,
            "memory_total_bytes": int(total * 1024 * 1024) if total is not None else None,
            "memory_used_bytes": int(used * 1024 * 1024) if used is not None else None,
            "utilization_percent": percent,
        })
    if not gpus:
        return "unavailable", []
    if len(gpus) != expected:
        return "mismatch", gpus
    return "fresh", gpus


def sample(cgroup_root, home, expected_gpus, interval, gpu_tool, volume=None):
    cpu = parse_cpu_max(cgroup_root)
    started = time.monotonic()
    first = cpu_usage_usec(cgroup_root)
    time.sleep(max(interval, 0))
    second = cpu_usage_usec(cgroup_root)
    elapsed = max(time.monotonic() - started, 1e-6)
    cpu["usage_vcpu"] = None
    cpu["usage_percent_of_limit"] = None
    if cpu.get("status") == "fresh" and isinstance(first, int) and isinstance(second, int):
        if second < first:
            cpu["status"] = "unknown"
            cpu["reason"] = "counter reset/decrease"
        else:
            used = (second - first) / 1_000_000
            vcpu = used / elapsed
            cpu["usage_vcpu"] = round(vcpu, 6)
            cpu["usage_percent_of_limit"] = round(vcpu / cpu["limit_vcpu"] * 100, 4)
    memory = read_memory(cgroup_root)
    disk = read_disk(home, volume)
    gpus_status, gpus = read_gpus(expected_gpus, gpu_tool)
    return {
        "schema_version": 1,
        "owner_id": os.environ.get("CODER_OWNER_ID"),
        "workspace_id": os.environ.get("CODER_WORKSPACE_ID"),
        "pod_name": os.environ.get("POD_NAME"),
        "collected_at": now(),
        "cpu": cpu,
        "memory": memory,
        "gpus_status": gpus_status,
        "gpus": gpus,
        "disk": disk,
    }


def render_text(document):
    cpu, memory, disk = document["cpu"], document["memory"], document["disk"]
    lines = ["workspace_runtime_v1 collected_at=" + document["collected_at"]]
    lines.append("cpu: status=%s limit_vcpu=%s usage_vcpu=%s percent=%s" % (
        cpu.get("status"), cpu.get("limit_vcpu"), cpu.get("usage_vcpu"),
        cpu.get("usage_percent_of_limit")))
    lines.append("memory: status=%s used_bytes=%s limit_bytes=%s includes_cache=%s" % (
        memory.get("status"), memory.get("used_bytes"), memory.get("limit_bytes"),
        memory.get("includes_cache")))
    if document["gpus"]:
        for gpu in document["gpus"]:
            lines.append("gpu: uuid=%s model=%s memory_used_bytes=%s memory_total_bytes=%s utilization_percent=%s" % (
                gpu.get("uuid"), gpu.get("model"), gpu.get("memory_used_bytes"),
                gpu.get("memory_total_bytes"), gpu.get("utilization_percent")))
    lines.append("gpus_status: %s count=%s expected=%s" % (
        document["gpus_status"], len(document["gpus"]), document.get("expected_gpus")))
    lines.append("disk: status=%s path=%s volume=%s total_bytes=%s used_bytes=%s available_bytes=%s" % (
        disk.get("status"), disk.get("path"), disk.get("volume"), disk.get("total_bytes"),
        disk.get("used_bytes"), disk.get("available_bytes")))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cgroup-root", default="/sys/fs/cgroup")
    parser.add_argument("--home", default=os.environ.get("HOME", "/home/dev"))
    parser.add_argument("--volume", default=os.environ.get("WORKSPACE_HOME_VOLUME"))
    parser.add_argument("--expected-gpus", type=int, default=int(os.environ.get("EXPECTED_GPUS", "0")))
    parser.add_argument("--gpu-tool", default=os.environ.get("NVIDIA_SMI", "nvidia-smi"))
    parser.add_argument("--interval", type=float, default=0.5)
    parser.add_argument("--format", choices=("json", "text"), default="json")
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--period", type=float, default=5)
    args = parser.parse_args()
    if not (pathlib.Path(args.cgroup_root) / "cgroup.controllers").exists():
        print(json.dumps({"schema_version": 1, "owner_id": os.environ.get("CODER_OWNER_ID"),
                          "workspace_id": os.environ.get("CODER_WORKSPACE_ID"),
                          "cpu": {"status": "unsupported"}, "memory": {"status": "unsupported"},
                          "gpus_status": "unavailable", "gpus": [],
                          "disk": read_disk(args.home, args.volume)}))
        return 2
    stop = False

    def handler(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, handler)
    signal.signal(signal.SIGINT, handler)
    while True:
        document = sample(args.cgroup_root, args.home, args.expected_gpus, args.interval,
                          args.gpu_tool, args.volume)
        document["expected_gpus"] = args.expected_gpus
        print(json.dumps(document, sort_keys=True) if args.format == "json" else render_text(document))
        if not args.watch or stop:
            break
        deadline = time.monotonic() + args.period
        while time.monotonic() < deadline and not stop:
            time.sleep(min(0.5, deadline - time.monotonic()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
