#!/usr/bin/env python3
"""Workspace-local htop-style monitor (cgroup v2 + visible GPUs + visible processes)."""
import argparse, curses, importlib.util, os, pathlib, signal, sys, time

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("workspace_status", HERE / "workspace-status.py")
status = importlib.util.module_from_spec(spec); spec.loader.exec_module(status)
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
            uid = (entry / "status").read_text().split("Uid:")[1].split()[0] if "Uid:" in (entry / "status").read_text() else None
        except (OSError, ValueError, IndexError):
            continue
        processes.append({"pid": pid, "comm": comm, "state": state, "ticks": ticks,
                          "starttime": starttime, "rss": rss, "uid": uid})
    return processes


def cpu_percent(pid, starttime, ticks, previous, elapsed, limit):
    old = previous.get(pid)
    if not old or old["starttime"] != starttime or ticks < old["ticks"] or elapsed <= 0 or not limit:
        return 0.0
    cores = ((ticks - old["ticks"]) / HZ) / elapsed
    return round(min(cores / limit * 100, 100.0), 1)


def collect(processes, memory_limit, cpu_limit, expected_gpus, gpu_tool, volume):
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
    gpus_status, gpus = status.read_gpus(expected_gpus, gpu_tool)
    return {"processes": processes, "gpus_status": gpus_status, "gpus": gpus,
            "volume": volume, "elapsed": elapsed}


def units(value, suffix="B"):
    if value is None:
        return "未知"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return ("%d %s" % (value, unit)) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024


def bar(percent, width=20):
    filled = max(0, min(width, int((percent or 0) / 100 * width)))
    return "[" + "#" * filled + "-" * (width - filled) + "]"


def meter(status, percent, unlimited=False):
    if status == "unlimited":
        return "[无上限]"
    if status != "fresh" or percent is None:
        return "[未知]"
    return bar(percent)


def render_text(document, process_document, sort="cpu", search=""):
    cpu, memory, disk = document["cpu"], document["memory"], document["disk"]
    lines = ["工作区资源监控  采样 %s" % document["collected_at"],
             "CPU  %s  %s vCPU / %s vCPU  %s" % (
                 meter(cpu.get("status"), cpu.get("usage_percent_of_limit")),
                 cpu.get("usage_vcpu"), cpu.get("limit_vcpu"), cpu.get("status")),
             "内存 %s  %s / %s（含缓存 %s）%s" % (
                 meter(memory.get("status"),
                       (memory.get("used_bytes") or 0) / memory["limit_bytes"] * 100
                       if memory.get("limit_bytes") and memory.get("status") == "fresh" else None),
                 units(memory.get("used_bytes")), units(memory.get("limit_bytes")),
                 memory.get("includes_cache"), memory.get("status")),
             "个人盘 %s：%s / %s，可用 %s" % (disk.get("path"), units(disk.get("used_bytes")),
                                            units(disk.get("total_bytes")), units(disk.get("available_bytes")))]
    gs = process_document["gpus_status"]
    lines.append("GPU 状态：%s（预期 %s，可见 %d）" % (
        gs, document.get("expected_gpus"), len(process_document["gpus"])))
    if gs == "none":
        lines.append("  未分配 GPU")
    elif gs != "fresh":
        lines.append("  GPU 无法采集或与分配不符，不展示卡详情")
    else:
        for gpu in process_document["gpus"]:
            used, total = gpu.get("memory_used_bytes"), gpu.get("memory_total_bytes")
            pct = used / total * 100 if used is not None and total else None
            lines.append("  %s  %s  显存 %s / %s %s  利用率 %s%%" % (
                gpu.get("uuid") or "未知", gpu.get("model") or "未知", units(used),
                units(total), meter("fresh", pct) if pct is not None else "[未知]",
                "未知" if gpu.get("utilization_percent") is None else gpu.get("utilization_percent")))
    processes = [p for p in process_document["processes"] if search.lower() in (p["comm"] or "").lower()]
    key = "rss" if sort == "mem" else "cpu_percent"
    processes.sort(key=lambda p: p.get(key) or 0, reverse=True)
    lines.append("进程（%d，按%s排序）" % (len(processes), "内存" if sort == "mem" else "CPU"))
    lines.append("  PID   程序                  CPU%%   内存RSS       占比    状态")
    for process in processes[:15]:
        lines.append("  %-5d %-20s %5.1f  %-12s %5s%%  %s" % (
            process["pid"], process["comm"][:20], process["cpu_percent"],
            units(process["rss"]), process["rss_percent"], process["state"]))
    return "\n".join(lines)


def tui(stdscr, args):
    curses.curs_set(0); stdscr.nodelay(True); stdscr.timeout(100)
    paused = False; sort = getattr(args, "sort", "cpu"); search = getattr(args, "search", "")
    query = None; offset = 0; message = ""
    last_document = None; last_process_document = None
    while True:
        document = status.sample(args.cgroup_root, args.home, args.expected_gpus,
                                 args.interval, args.gpu_tool, args.volume)
        document["expected_gpus"] = args.expected_gpus
        process_document = collect(read_processes(), document["memory"].get("limit_bytes"),
                                   document["cpu"].get("limit_vcpu"), args.expected_gpus,
                                   args.gpu_tool, args.volume)
        if not paused:
            last_document, last_process_document = document, process_document
        else:
            document, process_document = last_document, last_process_document
        stdscr.erase()
        height, width = stdscr.getmaxyx()
        if document is None:
            stdscr.refresh(); continue

        def put(row, text):
            if 0 <= row < height and width > 0:
                stdscr.addnstr(row, 0, str(text), max(1, width - 1))

        cpu, memory, disk = document["cpu"], document["memory"], document["disk"]
        if height < 5:
            put(0, "窗口过小 %dx%d  q/Ctrl-C 退出" % (width, height))
            put(1, "CPU %s/%s  内存 %s" % (cpu.get("usage_vcpu"), cpu.get("limit_vcpu"),
                                           units(memory.get("used_bytes"))))
            stdscr.refresh()
            key = stdscr.getch()
            if key in (ord("q"), 27, 3):
                return
            continue
        put(0, "工作区资源监控 q退出 空格暂停 c/C CPU m/M 内存 /搜索 ↑↓滚动 " + message)
        put(1, "CPU %s %s/%s vCPU" % (meter(cpu.get("status"), cpu.get("usage_percent_of_limit")),
                                      cpu.get("usage_vcpu"), cpu.get("limit_vcpu")))
        mem_pct = ((memory.get("used_bytes") or 0) / memory["limit_bytes"] * 100
                   if memory.get("limit_bytes") and memory.get("status") == "fresh" else None)
        put(2, "内存 %s %s/%s 盘 %s/%s" % (meter(memory.get("status"), mem_pct),
                                          units(memory.get("used_bytes")),
                                          units(memory.get("limit_bytes")),
                                          units(disk.get("used_bytes")), units(disk.get("total_bytes"))))
        gs = process_document["gpus_status"]
        gpu_lines = []
        if gs == "fresh":
            for gpu in process_document["gpus"]:
                used, total = gpu.get("memory_used_bytes"), gpu.get("memory_total_bytes")
                pct = used / total * 100 if used is not None and total else None
                util = gpu.get("utilization_percent")
                gpu_lines.append("GPU %s %s 显存 %s/%s %s 利用率 %s%%" % (
                    gpu.get("uuid") or "未知", gpu.get("model") or "未知", units(used), units(total),
                    meter("fresh", pct) if pct is not None else "[未知]",
                    "未知" if util is None else util))
        elif gs == "none":
            gpu_lines = ["GPU 未分配（预期 0）"]
        else:
            gpu_lines = ["GPU 无法采集或与分配不符（%s），不展示卡详情" % gs]
        available = max(0, height - 5 - 1)  # top 3 + process header + footer, at least 1 table row
        shown = gpu_lines[:available]
        if len(gpu_lines) > available:
            if available == 0:
                shown = []
                put(3, "GPU 区不可见（窗口不足），共 %d 行" % len(gpu_lines))
            else:
                shown = gpu_lines[:available - 1] + ["…还有 %d 张卡未显示（窗口不足）" % (len(gpu_lines) - (available - 1))]
        for index, line in enumerate(shown):
            put(3 + index, line)
        header_row = 3 + len(shown if available else 1)
        if available == 0:
            header_row = 4
        put(header_row, "  PID   程序                  CPU%   RSS        占比  状态")
        visible = [p for p in process_document["processes"] if search.lower() in (p["comm"] or "").lower()]
        visible.sort(key=lambda p: p.get("rss" if sort == "mem" else "cpu_percent") or 0, reverse=True)
        rows = max(0, height - 1 - (header_row + 1))
        offset = max(0, min(offset, max(0, len(visible) - rows)))
        for index, process in enumerate(visible[offset:offset + rows]):
            put(header_row + 1 + index, "  %-5d %-20s %5.1f %-11s %5s%% %s" % (
                process["pid"], process["comm"][:20], process["cpu_percent"], units(process["rss"]),
                process["rss_percent"], process["state"]))
        put(height - 1, "q退出 空格暂停 c/m排序 /搜索 ↑↓滚动")
        stdscr.refresh()
        if query is not None:
            curses.echo(); stdscr.timeout(-1)
            try:
                put(height - 1, "搜索: ")
                search = stdscr.getstr(height - 1, 6, 40).decode(errors="ignore")
            except (curses.error, EOFError):
                pass
            query = None; curses.noecho(); stdscr.timeout(100); continue
        key = stdscr.getch()
        if key in (ord("q"), 27, 3):
            return
        if key == ord(" "):
            paused = not paused; message = "暂停" if paused else ""
        elif key in (ord("c"), ord("C")):
            sort = "cpu"
        elif key in (ord("m"), ord("M")):
            sort = "mem"
        elif key == ord("/"):
            query = True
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
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--period", type=float, default=None,
                        help="refresh period for --watch; defaults to --interval")
    parser.add_argument("--format", choices=("json", "text"), default=None)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--sort", choices=("cpu", "mem"), default="cpu")
    parser.add_argument("--search", default="")
    args = parser.parse_args()
    args.period = args.period if args.period is not None else args.interval
    interactive = sys.stdout.isatty() and args.format is None and not args.watch
    if interactive or (sys.stdout.isatty() and args.format is None):
        try:
            curses.wrapper(tui, args)
        except KeyboardInterrupt:
            pass
        return 0
    stop = False

    def handler(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, handler)
    signal.signal(signal.SIGINT, handler)

    def frame():
        document = status.sample(args.cgroup_root, args.home, args.expected_gpus,
                                 args.interval, args.gpu_tool, args.volume)
        document["expected_gpus"] = args.expected_gpus
        if args.format == "json":
            import json
            return json.dumps(document, sort_keys=True)
        first = read_processes()
        collect(first, document["memory"].get("limit_bytes"), document["cpu"].get("limit_vcpu"),
                args.expected_gpus, args.gpu_tool, args.volume)
        time.sleep(min(0.2, max(args.interval, 0.05)))
        process_document = collect(read_processes(), document["memory"].get("limit_bytes"),
                                   document["cpu"].get("limit_vcpu"), args.expected_gpus,
                                   args.gpu_tool, args.volume)
        return render_text(document, process_document, args.sort, args.search)

    while not stop:
        print(frame(), flush=True)
        if not args.watch:
            break
        deadline = time.monotonic() + args.period
        while time.monotonic() < deadline and not stop:
            time.sleep(min(0.1, deadline - time.monotonic()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
