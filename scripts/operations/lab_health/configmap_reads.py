"""Compare three independent API-server counts without guessing who issued a read.

A cached LIST need not hit etcd. An internal consistency check can read from
storage without a matching HTTP LIST. Fetched objects can include duplicates.
"""

import re
from dataclasses import dataclass

FETCH = 'apiserver_storage_list_fetched_objects_total{'
CHECK = 'apiserver_storage_consistency_checks_total{'
PREFIXES = (FETCH, CHECK)
RESOURCE = re.compile(r'[{,]resource="configmaps"(?=[,}])')
LABEL = re.compile(r'[{,](group|status|scope)="([^"\\]*)"(?=[,}])')
STATUSES = {'success', 'failure', 'error'}


def key(series):
    """Keep only the built-in resource. Optional series may vary with the API version."""
    if not RESOURCE.search(series):
        return None
    fields = LABEL.findall(series)
    labels = dict(fields)
    if len(labels) != len(fields) or 'group' not in labels or not series.endswith('}'):
        raise ValueError('unexpected ConfigMap storage labels')
    if labels['group']:
        return None
    if series.startswith(FETCH):
        return 'objects'
    if labels.get('status') not in STATUSES:
        raise ValueError('unknown consistency status')
    return labels['status']


def complete(counts):
    return counts is not None and 'objects' in counts and bool(STATUSES.intersection(counts))


@dataclass
class Lists:
    cluster: int = 0
    namespaced: int = 0
    unknown: bool = False

    def record(self, series, count):
        fields = LABEL.findall(series)
        labels = dict(fields)
        if len(labels) != len(fields) or 'group' not in labels:
            self.unknown = True
        elif labels['group']:
            return
        elif labels.get('scope') == 'cluster':
            self.cluster += count
        elif labels.get('scope') == 'namespace':
            self.namespaced += count
        else:
            self.unknown = True

    def describe(self, storage):
        """An empty dict means both optional families were absent throughout."""
        if storage == {} and not (self.cluster or self.namespaced or self.unknown):
            return '', False
        detail = (
            '。ConfigMap 列举范围不明'
            if self.unknown
            else f'。ConfigMap 列举全局 {self.cluster} 次、按命名空间 {self.namespaced} 次'
        )
        if storage is None:
            return detail + '，存储与缓存指标不完整', True
        if not storage:
            return detail, self.unknown
        failures, errors = storage.get('failure', 0), storage.get('error', 0)
        detail += (
            f'，存储层累计读取 {storage["objects"]} 项，缓存核对成功 {storage.get("success", 0)} 次'
            f'、不一致 {failures} 次、出错 {errors} 次'
        )
        return detail, self.unknown or failures > 0 or errors > 0
