"""Shared exit codes and human-readable or JSON output for lab checks."""
from dataclasses import asdict
from datetime import datetime, timezone
import json


def output(items, machine):
    counts = {name: sum(r.status == name for r in items) for name in ('ok', 'warn', 'fail')}
    status = 'fail' if counts['fail'] else 'warn' if counts['warn'] else 'ok'
    if machine:
        print(json.dumps(dict(version=1, time=datetime.now(timezone.utc).isoformat(), status=status,
                              counts=counts, results=[asdict(r) for r in items]), ensure_ascii=False))
    else:
        badge = {'ok': '通过', 'warn': '留意', 'fail': '异常'}
        for row in sorted(items, key=lambda r: ('fail', 'warn', 'ok').index(r.status)):
            print(f'[{badge[row.status]}] {row.label}  {row.detail}')
        print(f"\n{counts['ok']} 项通过，{counts['warn']} 项留意，{counts['fail']} 项异常")
    return {'ok': 0, 'warn': 1, 'fail': 2}[status]
