"""Shared exit codes and human-readable or JSON output for lab checks."""

from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
import sys


def write_line(text=''):
    """Keep the check's exit status when a downstream reader (e.g. head) finishes early."""
    try:
        print(text, flush=True)
    except BrokenPipeError:
        # Redirect only this output descriptor. A failed pipe can otherwise
        # raise again on interpreter shutdown and mask a warning or failure.
        with open(os.devnull, 'wb') as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())


def formats(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--json', action='store_true', help='输出便于比较的 JSON')
    group.add_argument('--brief', action='store_true', help='只显示异常、留意项和检查总数')
    return group


def output(items, machine, *, brief=False):
    items = list(items)
    counts = {name: sum(r.status == name for r in items) for name in ('ok', 'warn', 'fail')}
    status = 'fail' if counts['fail'] else 'warn' if counts['warn'] else 'ok'
    if machine:
        write_line(
            json.dumps(
                dict(
                    version=1,
                    time=datetime.now(timezone.utc).isoformat(),
                    status=status,
                    counts=counts,
                    results=[asdict(r) for r in items],
                ),
                ensure_ascii=False,
            )
        )
    else:
        badge = {'ok': '通过', 'warn': '留意', 'fail': '异常'}
        visible = [row for row in items if not brief or row.status != 'ok']
        for row in sorted(visible, key=lambda r: ('fail', 'warn', 'ok').index(r.status)):
            write_line(f'[{badge[row.status]}] {row.label}  {row.detail}')
        if visible:
            write_line()
        write_line(f'{counts["ok"]} 项通过，{counts["warn"]} 项留意，{counts["fail"]} 项异常')
    return {'ok': 0, 'warn': 1, 'fail': 2}[status]
