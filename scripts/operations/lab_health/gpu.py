"""Compare GPU telemetry, node labels and images with the approved inventory."""

import json
import re

from compute_fleet import NODES
from r72 import hardware
from training_catalog import environments
from . import Result, age_seconds, check, observe

DIGEST = r'jsonpath={.spec.template.metadata.annotations.lab\.example/binary-sha256}'
FRESH = r'jsonpath={.spec.template.spec.containers[0].env[?(@.name=="LAB_RESOURCES_FRESH_SECONDS")].value}'
UUID = re.compile('GPU-[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}')


def history(kube):
    """Live telemetry can be healthy even if the history writer has stopped."""
    row = kube.gpu_history()
    key, label = 'gpu_history', '显卡历史记录'
    fields = ('fresh', 'capacity', 'measured', 'known')
    if (not isinstance(row, dict) or row.keys() != {'since', 'received', 'last', *fields}
            or any(type(row[k]) is not int or row[k] < 0 for k in fields)
            or max(row['measured'], row['known']) > row['capacity']):
        raise ValueError('invalid GPU history totals')
    if row['since'] is None:
        yield Result(key, label, 'warn', '未开始记录，请检查 Policy 显卡采集')
        return
    if age_seconds(row['received']) >= 120:
        yield Result(key, label, 'fail', '采集进度超过 2 分钟未更新，请检查 Policy 写入和时钟')
        return
    if not row['measured'] and age_seconds(row['since']) < 120:
        yield Result(key, label, 'warn', '刚开始记录，等待连续的显卡读数')
        return
    if not row['measured'] or age_seconds(row['last']) >= 120:
        yield Result(key, label, 'fail', '没有近期有效计算读数，请核对节点采集和历史写入')
        return
    expected = sum(n.cards for n in NODES.values())
    fresh = row['fresh']
    summary = f'{fresh}/{expected} 张卡有新读数'
    if fresh != expected:
        yield Result(key, label, 'warn', summary + '，请核对采样时间和节点清单')
        return
    if not row['known']:
        yield Result(key, label, 'warn', summary + '，近期无有效分配记录，请核对设备分配采集')
        return
    coverage = 100 * row['measured'] / row['capacity']
    yield Result(key, label, 'ok', summary + f'，本小时和上小时合计采样覆盖率 {coverage:.1f}%')


def inventory(table):
    """Image listings can be truncated. Missing entries require a cache check."""
    unexpected = [
        name
        for name, row in table.items()
        if name not in NODES
        and (
            row['metadata'].get('labels', {}).get('lab.example/role') == 'compute'
            or int(row['status'].get('capacity', {}).get('nvidia.com/gpu', 0)) > 0
            or int(row['status'].get('allocatable', {}).get('nvidia.com/gpu', 0)) > 0
        )
    ]
    missing, misplaced, cards = [], [], {}
    for name, node in NODES.items():
        row = table.get(name, {})
        labels = row.get('metadata', {}).get('labels', {})
        status = row.get('status', {})
        cards[name] = int(status.get('allocatable', {}).get('nvidia.com/gpu', 0))
        profiles = environments(node)
        device = profiles[0]
        selectors = {
            'kubernetes.io/hostname': name,
            'lab.example/role': 'compute',
            'lab.example/pool': 'gpu-' + device['gpu_tier'],
            'lab.example/gpu-model': device['node_model'],
        }
        if not selectors.items() <= labels.items():
            misplaced.append(name)
        cache = {tag for entry in status.get('images', []) for tag in entry.get('names', [])}
        if any('lab.local/gpu-dev@' + p['image_digest'] not in cache for p in profiles):
            missing.append(name)

    detail = '，'.join(f'{name} 上报 {count} 张' for name, count in sorted(cards.items()))
    yield check(
        'cards',
        '集群显卡容量',
        all(n.cards == cards[n.name] for n in NODES.values()),
        detail + '，含已占用',
        detail + '，请检查设备插件和登记数量',
    )
    yield check(
        'gpu_hosts',
        '训练节点',
        not unexpected and not misplaced,
        f'{len(NODES)} 台，节点标签与机型匹配',
        '请核对计算节点清单和标签 ' + ', '.join(sorted(unexpected + misplaced)),
    )
    yield check(
        'gpu_images',
        '训练镜像',
        not missing,
        '已在各计算节点核对镜像摘要',
        '需到节点核对本地缓存 ' + ', '.join(sorted(missing)),
        warning=True,
    )


def cuda(version):
    if not isinstance(version, str) or not re.fullmatch(r'[0-9]{1,2}\.[0-9]{1,2}', version):
        return ()
    return tuple(map(int, version.split('.')))


def problem(sample, seconds, node, seen):
    """Only count coherent samples. Never include a raw device ID in a report."""
    if age_seconds(sample.get('observedAt')) >= min(seconds, 600):
        return '采样时间缺失、过期或时钟偏差过大'
    cards = sample.get('gpus', [])
    if (
        len(cards) != node.cards
        or any(type(c.get('index')) is not int for c in cards)
        or {c['index'] for c in cards} != set(range(node.cards))
    ):
        return f'需要 {node.cards} 张不同编号的卡'
    ids = set()
    drivers = set()
    profiles = environments(node)
    device = profiles[0]
    for card in cards:
        key = card.get('uuid')
        if not isinstance(key, str) or not UUID.fullmatch(key) or key.lower() in ids or key.lower() in seen:
            return '设备标识缺失、格式异常或重复'
        ids.add(key.lower())
        details = card.get('details') or {}
        if (
            card.get('model') != device['product']
            or card.get('memoryTotalMiB') != device['visible_memory_mib']
            or details.get('compute_capability') != device['compute_capability']
        ):
            return '核对型号、可见显存、算力和采集器版本'
        driver, support = details.get('driver'), details.get('driver_cuda')
        if not isinstance(driver, str) or not re.fullmatch(r'[0-9]{1,4}(?:\.[0-9]{1,4}){1,2}', driver):
            return '缺少有效的驱动版本'
        if any(not cuda(p['cuda']) or cuda(support) < cuda(p['cuda']) for p in profiles):
            return '驱动支持的 CUDA 版本未知或低于任务镜像'
        drivers.add((driver, support))
    if len(drivers) != 1:
        return '同一台机器上的显卡报告的驱动信息不一致'
    seen.update(ids)
    return ''


def node_report(kube, node, seconds, seen):
    digest = kube.get('deployment', 'gpu-collector-' + node.name, '-n', 'lab-gpu-telemetry', output=DIGEST)
    if digest != hardware.SENSOR:
        return '', '采集器版本不匹配'
    sample = json.loads(
        kube.get('configmap', node.name, '-n', 'lab-resources', output='jsonpath={.data.sample}')
    )
    error = problem(sample, seconds, node, seen)
    if error:
        return '', error
    d = sample['gpus'][0]['details']
    profiles = environments(node)
    images = '、'.join(sorted({p['cuda'] for p in profiles}, key=cuda))
    return (
        f'{node.cards} 张 {profiles[0]["product"]}，驱动 {d["driver"]} 支持至 CUDA {d["driver_cuda"]}，'
        f'镜像 CUDA {images}',
        '',
    )


def telemetry(kube):
    seen = set()
    seconds = 120

    def inspect_reader():
        nonlocal seconds
        reader = kube.get('deployment', 'lab-resources', '-n', 'lab-resources', output=DIGEST)
        ttl = int(kube.get('deployment', 'lab-resources', '-n', 'lab-resources', output=FRESH) or 120)
        if 10 <= ttl <= 3600:
            seconds = ttl
        yield check(
            'gpu_reader',
            '显卡信息服务',
            reader == hardware.READER and seconds == ttl,
            '版本与采样有效期已核对',
            '核对 Resources 发布版本和采样有效期',
        )

    yield from observe('gpu_reader', '显卡信息服务', inspect_reader, '核对 Resources 服务状态')
    for node in NODES.values():
        key = 'gpu_' + node.name
        title = node.name + ' 显卡采样'

        def inspect():
            summary, error = node_report(kube, node, seconds, seen)
            yield check(key, title, not error, summary, error)

        yield from observe(key, title, inspect, '核对该节点采集器和最新样本')
