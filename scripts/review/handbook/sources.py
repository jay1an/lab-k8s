"""Validate a completed review and read only its declared, local illustrations."""

from base64 import b64encode
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import struct
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
LAB_TIME = timezone(timedelta(hours=8))


def regular(path, limit):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise ValueError(f'缺少或无法验证 {path.name}')
    return path.read_bytes()


def review(folder, revision, groups, flags):
    raw = regular(folder / 'summary.json', 4096)
    record = json.loads(raw)
    expected = {'version', 'revision', 'groups', 'flags', 'started_utc', 'status', 'duration_seconds'}
    if (set(record) != expected or record['version'] != 1 or record['status'] != 'passed'
            or record['revision'] != revision or record['groups'] != list(groups)
            or record['flags'] != list(flags) or not re.fullmatch(r'[a-f0-9]{40}', revision)):
        raise ValueError('请使用当前提交通过 --committed --full 生成的完整验收记录')
    seconds = record['duration_seconds']
    if type(seconds) not in (int, float) or not 0 < seconds < float('inf'):
        raise ValueError('验收耗时无效')
    date = datetime.fromisoformat(record['started_utc'])
    if date.utcoffset() != timedelta() or date.isoformat(timespec='seconds') != record['started_utc']:
        raise ValueError('验收时间无效')
    return record, date.astimezone(LAB_TIME).date()


class Screenshots:
    def __init__(self, folder, revision):
        index = json.loads(regular(folder / 'screenshots.json', 1024 * 1024))
        runs = list(folder.glob('local-check-*'))
        if (index['revision'] != revision or len(runs) != 1 or runs[0].is_symlink()
                or not runs[0].is_dir()):
            raise ValueError('截图与提交不对应，或存在多个测试目录')
        self.folder = runs[0]
        self.digests = index['files']

    def photo(self, name):
        if not re.fullmatch('[a-z0-9-]+', name):
            raise ValueError('请使用独立验收场景名')
        path = self.folder / (name + '.png')
        data = regular(path, 4 * 1024 * 1024)
        digest = self.digests.get(self.folder.name + '/' + path.name)
        if (digest != sha256(data).hexdigest() or data[:16] != b'\x89PNG\r\n\x1a\n\0\0\0\rIHDR'
                or data[-12:] != b'\0\0\0\0IEND\xaeB\x60\x82'):
            raise ValueError(f'验收截图缺失或已改变 {path.name}')
        width, height = struct.unpack('>II', data[16:24])
        return dict(src='data:image/png;base64,' + b64encode(data).decode('ascii'), width=width, height=height)


def dependencies(folder, lock=HERE / 'linux-cp312.lock'):
    """Include exactly the approved wheels. Never redistribute adjacent files."""
    expected = {}
    for line in lock.read_text().splitlines():
        if line and not line.startswith('#'):
            name, digest = line.split(' --hash=sha256:')
            expected[name] = digest
    wheels = {}
    for file in sorted(folder.glob('*.whl')):
        if not re.fullmatch(r'[\w.-]+\.whl', file.name, re.ASCII):
            raise ValueError('离线包文件名无效')
        name, version, _ = file.name.split('-', 2)
        key = name.lower().replace('_', '-') + '==' + version
        data = regular(file, 32 * 1024 * 1024)
        if expected.pop(key, None) != sha256(data).hexdigest():
            raise ValueError(f'离线包未锁定或已改变 {file.name}')
        with ZipFile(BytesIO(data)) as wheel:
            if wheel.testzip() is not None:
                raise ValueError(f'离线包损坏 {file.name}')
        wheels[file.name] = data
    if expected or not wheels:
        raise ValueError('缺少离线依赖 ' + ', '.join(expected))
    return wheels
