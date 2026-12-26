"""Offline release manifest for operators and the current handover report."""

from dataclasses import asdict

from r71.versions import (
    CATALOG,
    CLOUD_APPS,
    CURRENT,
    CURRENT_STEP,
    STUDENT_INVENTORY,
    STUDENT_OPERATOR,
    TEMPLATES,
)
from r72 import hardware

from .edge import PORTAL, PORTAL_REVISION
from .personal import release as personal_release


def versions():
    return {
        'backend': CURRENT_STEP,
        'portal': {'commit': PORTAL_REVISION, 'release': PORTAL},
        'policy': asdict(CURRENT.api),
        'runtime': asdict(CURRENT.controller),
        'student_operator': {'commit': STUDENT_OPERATOR, 'inventory': STUDENT_INVENTORY},
        'personal_dav': personal_release(),
        'projects_dav': personal_release(projects_only=True),
        'gpu_telemetry': {
            'source': hardware.SENSOR_SOURCE,
            'reader_source': hardware.READER_SOURCE,
            'collector': hardware.SENSOR,
            'reader': hardware.READER,
        },
        'catalog': CATALOG,
        'templates': TEMPLATES,
        'cloud_apps': CLOUD_APPS.copy(),
    }


def markdown(pins):
    """Compact, reproducible appendix. Full IDs remain available via --json."""

    def binary(record):
        return f'`{record["source"][:12]}`，二进制 `{record["digest"][:12]}`'

    portal, worker = pins['portal'], pins['student_operator']
    telemetry = pins['gpu_telemetry']
    rows = [
        ('后端组合', f'`{pins["backend"]}`'),
        ('Policy', binary(pins['policy'])),
        ('Runtime', binary(pins['runtime'])),
        ('门户', f'`{portal["commit"][:12]}`，`{portal["release"]}`'),
        ('账号后台', f'`{worker["commit"][:12]}`，清单摘要 `{worker["inventory"][:12]}`'),
        ('网盘扩展', '、'.join(f'`{app}` `{rev[:12]}`' for app, rev in sorted(pins['cloud_apps'].items()))),
        ('实验盘文件服务', binary(pins['personal_dav'])),
        ('独立项目文件服务', binary(pins['projects_dav'])),
        (
            '显卡遥测',
            f'采集 `{telemetry["source"][:12]}`，二进制 `{telemetry["collector"][:12]}`，'
            f'读取 `{telemetry["reader_source"][:12]}`，二进制 `{telemetry["reader"][:12]}`',
        ),
        ('镜像目录', f'`{pins["catalog"]}`'),
    ]
    rows.extend(
        (f'工作区模板 `{name}`', f'`{version}`') for name, version in sorted(pins['templates'].items())
    )
    return '\n'.join(
        ['| 组件 | 来源和验收标识 |', '| --- | --- |', *(f'| {name} | {value} |' for name, value in rows)]
    )
