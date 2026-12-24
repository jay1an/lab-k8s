#!/usr/bin/env python3
"""查看当前工作区的资源使用情况。终端按 q 退出，Notebook 默认显示一次。"""
import argparse
from contextlib import suppress
import importlib.util
import json
import os
import pathlib
import signal
import sys
import time
import unicodedata

try:
    import curses
except ImportError:  # Minimal Python distributions can still report a snapshot.
    curses = None

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("workspace_status", HERE / "workspace-status.py")
status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(status)
HZ = os.sysconf("SC_CLK_TCK")
PAGE = os.sysconf("SC_PAGE_SIZE")
LAST = {}


def read_processes():
    processes = []
    for entry in pathlib.Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            comm = (entry / "comm").read_text(errors="ignore").strip()[:40]
            comm = "".join(ch for ch in comm if ch >= " " and ch != chr(127))
            raw = (entry / "stat").read_text()
            rest = raw[raw.rfind(")") + 2:].split()
            state = rest[0]
            ticks = int(rest[11]) + int(rest[12])
            starttime = int(rest[19])
            rss = int(rest[21]) * PAGE
        except (OSError, ValueError, IndexError):
            continue
        processes.append({"pid": pid, "comm": comm, "state": state, "ticks": ticks,
                          "starttime": starttime, "rss": rss})
    return processes


def cpu_percent(pid, starttime, ticks, previous, elapsed, limit):
    old = previous.get(pid)
    if not old or old["starttime"] != starttime or ticks < old["ticks"] or elapsed <= 0 or not limit:
        return 0.0
    cores = ((ticks - old["ticks"]) / HZ) / elapsed
    return round(min(cores / limit * 100, 100.0), 1)


def collect(processes, memory_limit, cpu_limit, expected_gpus, gpu_tool, volume, *, gpu_sample=None):
    global LAST
    now = time.monotonic()
    previous = LAST.get("procs", {})
    previous_at = LAST.get("at")
    elapsed = (now - previous_at) if previous_at else 0.0
    for process in processes:
        process["cpu_percent"] = cpu_percent(process["pid"], process["starttime"], process["ticks"],
                                             previous, elapsed, cpu_limit)
        process["rss_percent"] = round(process["rss"] / memory_limit * 100, 1) if memory_limit else None
    LAST = {"at": now, "procs": {p["pid"]: p for p in processes}}
    gpus_status, gpus = gpu_sample if gpu_sample is not None else status.read_gpus(expected_gpus, gpu_tool)
    return {"processes": processes, "gpus_status": gpus_status, "gpus": gpus,
            "volume": volume, "elapsed": elapsed}


def units(value):
    if value is None:
        return "未知"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return ("%d %s" % (value, unit)) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024


def percent(used, total):
    if used is None or not total:
        return None
    return 100 * used / total


def format_percent(value):
    return "未知" if value is None else f"{value:.1f}%"


def resource_lines(document, *, compact=False):
    cpu, memory, disk = document["cpu"], document["memory"], document["disk"]
    usage = cpu.get("usage_vcpu")
    used = f"{usage:.2f}" if usage is not None else "未知"
    limit = cpu.get("limit_vcpu")
    cores = f"{limit:g}" if limit else "未知"
    cpu_pct = cpu.get("usage_percent_of_limit")
    ram_pct = percent(memory.get("used_bytes"), memory.get("limit_bytes"))
    disk_pct = percent(disk.get("used_bytes"), disk.get("total_bytes"))
    cpu_line = f"CPU     {used} / {cores} 核  {format_percent(cpu_pct)}"
    if cpu.get("status") == "unlimited":
        cpu_line = "CPU     无上限"
    ram_limit = "无上限" if memory.get("status") == "unlimited" else units(memory.get("limit_bytes"))
    ram_line = f"内存    {units(memory.get('used_bytes'))} / {ram_limit}"
    if ram_pct is not None:
        ram_line += "  " + format_percent(ram_pct)
    disk_line = f"个人盘  {units(disk.get('used_bytes'))} / {units(disk.get('total_bytes'))}"
    if compact:
        return [cpu_line + "    " + ram_line, disk_line + "  " + format_percent(disk_pct)]
    if memory.get("cache_bytes") is not None:
        ram_line += f"（含 {units(memory['cache_bytes'])} 缓存）"
    return [cpu_line, ram_line, disk_line + f"  可用 {units(disk.get('available_bytes'))}"]


def gpu_lines(sample):
    if sample["gpus_status"] == "none":
        return ["GPU     未分配"]
    if sample["gpus_status"] != "fresh":
        return ["GPU     暂时无法获取用量，或可见卡数与分配不符"]
    lines = []
    for index, gpu in enumerate(sample["gpus"]):
        model = gpu.get("model") or "未知"
        used, total = units(gpu.get("memory_used_bytes")), units(gpu.get("memory_total_bytes"))
        util = format_percent(gpu.get("utilization_percent"))
        # Keep usage visible on narrow terminals. Put identifiers at the end.
        lines.append(f"GPU {index}   {model}  利用率 {util}  显存 {used} / {total}  {gpu.get('uuid') or ''}".rstrip())
    return lines


def process_line(process):
    rss = units(process["rss"])
    share = format_percent(process["rss_percent"])
    return (f"  {process['pid']:>6}  {process['cpu_percent']:>5.1f}%  {rss:>10}  {share:>7}  "
            f"{process['state']}    {process['comm'][:32]}")


PROCESS_HEADER = "     PID    CPU%    常驻内存   内存占比  状态  程序"


def visible_processes(sample, sort, search):
    matches = [p for p in sample["processes"] if search.lower() in (p["comm"] or "").lower()]
    key = "rss" if sort == "mem" else "cpu_percent"
    return sorted(matches, key=lambda p: (p.get(key) or 0, p["rss"]), reverse=True)


def render_text(document, process_document, sort="cpu", search=""):
    lines = ["工作区资源监控  " + document["collected_at"]]
    lines.extend(resource_lines(document))
    lines.extend(gpu_lines(process_document))
    processes = visible_processes(process_document, sort, search)
    title = "内存" if sort == "mem" else "CPU"
    lines.extend(["", f"进程（{len(processes)}，按{title}排序）", PROCESS_HEADER])
    lines.extend(process_line(p) for p in processes[:15])
    return "\n".join(lines)


def notebook():
    # IPython can run !commands under a pseudo-terminal with both fds reporting
    # isatty(). There is no interactive keyboard for the command in a cell.
    return bool(os.environ.get("JPY_PARENT_PID") or os.environ.get("JPY_SESSION_NAME"))


def can_interact():
    if curses is None or notebook() or not (sys.stdin.isatty() and sys.stdout.isatty()):
        return False
    if os.environ.get("TERM", "").strip().lower() in ("", "dumb", "unknown"):
        return False
    try:
        curses.setupterm()
        return bool(curses.tigetstr("cup"))
    except curses.error:
        return False


def read_sample(args, *, processes):
    # Use a single cgroup interval for the workspace and process samples and
    # issue at most one nvidia-smi query per frame.
    if processes and not LAST:
        collect(read_processes(), None, None, 0, args.gpu_tool, args.volume, gpu_sample=("none", []))
    document = status.sample(args.cgroup_root, args.home, args.expected_gpus,
                             args.interval, args.gpu_tool, args.volume)
    document["expected_gpus"] = args.expected_gpus
    if not processes:
        return document, None
    gpu_sample = ((document["gpus_status"], document["gpus"])
                  if "gpus_status" in document else None)
    details = collect(read_processes(), document["memory"].get("limit_bytes"),
                      document["cpu"].get("limit_vcpu"), args.expected_gpus,
                      args.gpu_tool, args.volume, gpu_sample=gpu_sample)
    return document, details


def fit_cells(text, width):
    # addnstr counts characters, while full-width CJK labels use two cells.
    cells = 0
    for index, char in enumerate(text):
        cells += 2 if unicodedata.east_asian_width(char) in ("F", "W") else 1
        if cells > width:
            return text[:index]
    return text


def tui(stdscr, args):
    # Cursor visibility is optional on otherwise usable terminals.
    with suppress(curses.error):
        curses.curs_set(0)
    stdscr.nodelay(True)
    stdscr.timeout(100)
    sort, search = getattr(args, "sort", "cpu"), getattr(args, "search", "")
    paused = False
    offset = 0
    next_frame = 0.0
    document = details = None
    while True:
        if not paused and time.monotonic() >= next_frame:
            start = time.monotonic()
            document, details = read_sample(args, processes=True)
            next_frame = start + getattr(args, "period", 2.0)

        stdscr.erase()
        height, width = stdscr.getmaxyx()

        def put(row, text):
            if 0 <= row < height and width > 1:
                stdscr.addnstr(row, 0, fit_cells(text, width - 1), width - 1)

        rows = 1
        if height < 5:
            put(0, "窗口过小  q 退出")
            put(1, resource_lines(document, compact=True)[0])
        else:
            put(0, "工作区资源监控  q 退出" + ("  已暂停" if paused else ""))
            for row, line in enumerate(resource_lines(document, compact=True), start=1):
                put(row, line)
            lines = gpu_lines(details)
            available = max(1, height - 6)
            if len(lines) > available:
                lines = lines[:available - 1] + [f"GPU 还有 {len(lines) - available + 1} 张卡未显示"]
            for row, line in enumerate(lines, start=3):
                put(row, line)
            header = 3 + len(lines)
            if header < height - 1:
                put(header, PROCESS_HEADER)
            visible = visible_processes(details, sort, search)
            rows = max(0, height - header - 2)
            offset = max(0, min(offset, max(0, len(visible) - rows)))
            for row, process in enumerate(visible[offset:offset + rows], start=header + 1):
                put(row, process_line(process))
            put(height - 1, "q 退出  空格 暂停  c/m 排序  / 搜索  ↑↓ 滚动")

        stdscr.refresh()
        key = stdscr.getch()
        if key in (ord("q"), 27, 3):
            return
        if key == ord(" "):
            paused = not paused
        elif key in (ord("c"), ord("C"), ord("m"), ord("M")):
            sort = "mem" if chr(key).lower() == "m" else "cpu"
            offset = 0
        elif key == ord("/") and width > 8:
            stdscr.timeout(-1)
            try:
                curses.echo()
                put(height - 1, "搜索  " + " " * (width - 7))
                search = stdscr.getstr(height - 1, 6, min(width - 7, 40)).decode(errors="ignore")
                offset = 0
            except (curses.error, EOFError):
                pass
            finally:
                curses.noecho()
                stdscr.timeout(100)
        elif key in (curses.KEY_UP, ord("k")):
            offset -= 1
        elif key in (curses.KEY_DOWN, ord("j")):
            offset += 1
        elif key == curses.KEY_PPAGE:
            offset -= rows
        elif key == curses.KEY_NPAGE:
            offset += rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cgroup-root", default="/sys/fs/cgroup")
    parser.add_argument("--home", default=os.environ.get("HOME", "/home/dev"))
    parser.add_argument("--volume", default=os.environ.get("WORKSPACE_HOME_VOLUME"))
    parser.add_argument("--expected-gpus", type=int, default=int(os.environ.get("EXPECTED_GPUS", "0")))
    parser.add_argument("--gpu-tool", default=os.environ.get("NVIDIA_SMI", "nvidia-smi"))
    parser.add_argument("--interval", type=float, default=0.5, help="CPU 采样间隔（秒）")
    parser.add_argument("--period", type=float, default=None,
                        help="刷新周期（秒），默认 2 秒")
    parser.add_argument("--format", choices=("json", "text"), help="输出单次概览或 JSON，可配合 --watch")
    parser.add_argument("--watch", action="store_true", help="持续刷新文本或 JSON")
    parser.add_argument("--sort", choices=("cpu", "mem"), default="cpu")
    parser.add_argument("--search", default="")
    args = parser.parse_args()
    if not (0 <= args.interval < float("inf")):
        parser.error("--interval 需要非负的秒数")
    if args.period is not None and not (0 < args.period < float("inf")):
        parser.error("--period 需要正数秒")
    args.period = args.period if args.period is not None else 2.0
    if args.format is None and can_interact():
        try:
            curses.wrapper(tui, args)
            return 0
        except KeyboardInterrupt:
            return 0
        except curses.error:
            # A partial terminfo entry or a disconnected terminal should not
            # hide the workspace metrics. Re-sample once without controls.
            args.watch = False

    stop = False

    def handler(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, handler)
    signal.signal(signal.SIGINT, handler)

    def frame():
        document, details = read_sample(args, processes=args.format != "json")
        if args.format == "json":
            return json.dumps(document, sort_keys=True)
        return render_text(document, details, args.sort, args.search)

    while not stop:
        print(frame(), flush=True)
        if not args.watch:
            break
        deadline = time.monotonic() + args.period
        while time.monotonic() < deadline and not stop:
            time.sleep(max(0, min(0.1, deadline - time.monotonic())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
