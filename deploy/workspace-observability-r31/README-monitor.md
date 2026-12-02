# workspace-monitor (R32)

Workspace-local htop-style monitor; standard library + curses only.

```sh
python3 workspace-monitor.py                 # TTY: full-screen TUI, ~2s refresh
python3 workspace-monitor.py --watch         # same TUI
python3 workspace-monitor.py --format text   # Chinese multi-line with MiB/GiB and bars
python3 workspace-monitor.py --format json   # R31 workspace_runtime_v1 only, no ANSI/processes
python3 workspace-monitor.py --expected-gpus 1 --volume home-<uuid32>
```

TUI keys: `q`/Esc/Ctrl-C quit and restore terminal, space pause, `c/C` CPU sort, `m/M` memory
sort, `/` search process name, arrows/PgUp/PgDn scroll. CPU/RAM limits come only from the
container cgroup; disk only from Home; process CPU is a monotonic delta of `/proc/<pid>/stat`
against actual elapsed time, with starttime used to reject PID reuse and decreases marked 0.
Default column uses `comm`; cmdline/environ are never read. GPU section uses only visible
devices via the R31 `read_gpus` contract (`gpus_status=none|fresh|unavailable|mismatch`).

Install files for W3: `workspace-monitor.py` and `workspace-status.py` in the same directory
(the monitor imports the status module). Python 3.13.5 with curses; verify the login-shell
interpreter can import curses and run both scripts under a PTY.
