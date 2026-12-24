"""Report GPU telemetry readiness without reading student workloads or logs."""
import json
import re

from r72 import hardware
from . import age_seconds, check, observe

DIGEST = r'jsonpath={.spec.template.metadata.annotations.lab\.example/binary-sha256}'
FRESH = r'jsonpath={.spec.template.spec.containers[0].env[?(@.name=="LAB_RESOURCES_FRESH_SECONDS")].value}'


def cuda(version):
    if not isinstance(version, str) or not re.fullmatch(r'[0-9]{1,2}\.[0-9]{1,2}', version):
        return ()
    return tuple(map(int, version.split('.')))


def problem(sample, seconds):
    """Keep reports useful even if a collector returns an incomplete snapshot."""
    if age_seconds(sample.get('observedAt')) >= min(seconds, 600):
        return '采样时间缺失、过期或时钟偏差过大'
    cards = sample.get('gpus', [])
    if len(cards) != 2 or {c.get('index') for c in cards} != {0, 1}:
        return '需要两张不同编号的卡'
    drivers = set()
    for card in cards:
        details = card.get('details') or {}
        if card.get('model') != 'Tesla T4' or card.get('memoryTotalMiB') != 15360 or details.get('compute_capability') != '7.5':
            return '核对型号、可见显存、算力和采集器版本'
        driver, support = details.get('driver'), details.get('driver_cuda')
        if not isinstance(driver, str) or not re.fullmatch(r'[0-9]{1,4}(?:\.[0-9]{1,4}){1,2}', driver):
            return '缺少有效的驱动版本'
        if cuda(support) < cuda(hardware.TRAINING_CUDA):
            return '驱动支持的 CUDA 版本未知或低于任务镜像'
        drivers.add((driver, support))
    return '两张卡报告的驱动信息不一致' if len(drivers) != 1 else ''


def node_report(kube, node, seconds):
    digest = kube.get('deployment', 'gpu-collector-' + node, '-n', 'lab-gpu-telemetry', output=DIGEST)
    if digest != hardware.SENSOR:
        return '', '采集器版本不匹配'
    sample = json.loads(kube.get('configmap', node, '-n', 'lab-resources', output='jsonpath={.data.sample}'))
    error = problem(sample, seconds)
    if error:
        return '', error
    d = sample['gpus'][0]['details']
    return f"两张 T4，驱动 {d['driver']} 支持至 CUDA {d['driver_cuda']}，镜像 CUDA {hardware.TRAINING_CUDA}", ''


def telemetry(kube):
    reader = kube.get('deployment', 'lab-resources', '-n', 'lab-resources', output=DIGEST)
    seconds = int(kube.get('deployment', 'lab-resources', '-n', 'lab-resources', output=FRESH) or 120)
    yield check('gpu_reader', '显卡信息服务', reader == hardware.READER and 10 <= seconds <= 3600,
                '版本与采样有效期已核对', '核对 Resources 发布版本和采样有效期')
    for node in hardware.NODES:
        key = 'gpu_' + node
        title = node + ' 显卡采样'

        def inspect():
            summary, error = node_report(kube, node, seconds)
            yield check(key, title, not error, summary, error)

        yield from observe(key, title, inspect, '核对该节点采集器和最新样本')
