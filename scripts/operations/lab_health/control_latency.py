"""Timings of ordinary API resource requests in the two existing metric samples.

Use exact histogram boundaries, not an estimated percentile. Compare the same
label sets before summing. A reset in one resource must not be hidden by an
increase in another. No group names or other label values go in the report.
"""

from collections import defaultdict
import re
from typing import NamedTuple

from . import Result
from .control_activity import WRITE_VERBS

PREFIX = 'apiserver_request_duration_seconds_bucket{'
BUCKET = re.compile(r'(?:^|,)le="(0\.10*|1(?:\.0+)?|\+Inf)"(?:,|$)')
LABEL = re.compile(r'([a-zA-Z_]\w*)="([^"\\]*)"')
LABELS = ('control.latency', 'API 资源请求耗时')
TimeSeries = tuple[str, tuple[tuple[str, str], ...]]


class Counts(NamedTuple):
    through_100ms: int
    through_1s: int
    total: int

    def valid(self):
        return 0 <= self.through_100ms <= self.through_1s <= self.total


def read(lines, counter) -> dict[TimeSeries, Counts] | None:
    """An absent metric is optional. Incomplete or ambiguous buckets are not zero."""
    groups = defaultdict(dict)
    try:
        for line in lines:
            if not line.startswith(PREFIX):
                continue
            series, value = line[len(PREFIX):].rsplit('} ', 1)
            if not BUCKET.search(series):
                continue
            pairs = LABEL.findall(series)
            labels = dict(pairs)
            if len(labels) != len(pairs) or ','.join(f'{k}="{v}"' for k, v in pairs) != series:
                return None
            verb = labels['verb']
            if (not labels['resource'] or labels['subresource'] or labels['dry_run']
                    or (verb not in WRITE_VERBS and verb not in ('GET', 'LIST'))):
                continue
            bound = float(labels.pop('le'))
            kind = '写' if verb in WRITE_VERBS else '读'
            buckets = groups[kind, tuple(sorted(labels.items()))]
            if bound in buckets:
                return None
            buckets[bound] = counter(value)
        result = {key: Counts(values[0.1], values[1], values[float('inf')]) for key, values in groups.items()}
        return result if all(row.valid() for row in result.values()) else None
    except (KeyError, ValueError):
        return None


def totals(first, last):
    if not first or not last or not first.keys() <= last.keys():
        return None
    combined = {kind: Counts(0, 0, 0) for kind in ('读', '写')}
    for key, current in last.items():
        earlier = first.get(key, Counts(0, 0, 0))
        fast, within, total = (n - m for n, m in zip(current, earlier))
        if not 0 <= fast <= within <= total:
            return None
        kind, _ = key
        previous = combined[kind]
        combined[kind] = Counts(
            previous.through_100ms + fast, previous.through_1s + within, previous.total + total
        )
    return combined


def results(first, last):
    if first == last == {}:
        return
    rows = totals(first, last)
    if rows is None:
        yield Result(*LABELS, 'warn', '耗时分组不完整或计数变化异常，未计算慢请求次数')
        return
    details = []
    slow = False
    for label, (fast, within_second, count) in rows.items():
        if count:
            slow = slow or within_second < count
            details.append(
                f'{label} {count} 次，超过 100 ms 的有 {count - fast} 次，其中超过 1 秒的有 {count - within_second} 次'
            )
    if details:
        yield Result(*LABELS, 'warn' if slow else 'ok', '。'.join(details))
