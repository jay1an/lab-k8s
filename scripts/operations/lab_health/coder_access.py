"""Check the existing hourly Coder reader without opening a credential."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import shlex
import subprocess

from . import Result, age_seconds, check, observe

RECORD = re.compile(
    r'(\S+) (skip|renewed) expires=(\S+) scopes=verified rollout=ready workspaces=200'
)
LOCAL_TIME = timezone(timedelta(hours=8))


def scheduled(crontab, script):
    command = ['/usr/bin/python3', '-IB', str(script), '--apply']
    matches = []
    for line in crontab.splitlines():
        if str(script) not in line or line.lstrip().startswith('#'):
            continue
        matches.append(shlex.split(line))
    return matches == [['53', '*', '*', '*', '*', *command]]


def installation(folder):
    script = folder / 'check.py'
    reference = Path(__file__).resolve().parents[1] / 'coder_read_renew.py'
    crontab = subprocess.run(['crontab', '-l'], check=True, capture_output=True, text=True, timeout=5)
    intact = scheduled(crontab.stdout, script) and script.is_file() and not script.is_symlink()
    intact = intact and script.read_bytes() == reference.read_bytes()
    yield check('reader_schedule', '工作区读取自动续期', intact, '每小时第 53 分检查，到期前 48 小时续期',
                '核对 01 运维用户的定时条目及运行脚本版本')


def receipt(folder, now=None):
    now = now or datetime.now(timezone.utc)
    path = folder / 'last'
    key, title = 'reader_receipt', '工作区读取回执'
    failed = Result(key, title, 'fail', '未确认最近一次读取成功，请查看 lab-coder-read 日志')
    if (folder / 'pending').exists():
        yield Result(key, title, 'fail', '续期尚未完成，请核对 Policy 发布状态与续期日志')
        return
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 512:
        yield failed
        return
    record = RECORD.fullmatch(path.read_text().strip())
    if not record:
        yield failed
        return
    stamp, _, expiry = record.groups()
    try:
        age = age_seconds(stamp, now)
        expires = datetime.fromisoformat(expiry)
        remaining = (expires - now).total_seconds()
    except (ValueError, TypeError, OverflowError):
        yield failed
        return
    if age > 2 * 3600 or remaining <= 0:
        yield Result(key, title, 'fail', '回执过旧或访问已到期，请核对续期日志与工作区接口')
        return
    detail = f'{max(0, int(age / 60))} 分钟前 HTTP 200，有效至 {expires.astimezone(LOCAL_TIME):%m-%d %H:%M} UTC+8'
    yield check(key, title, age <= 75 * 60 and remaining > 48 * 3600, detail,
                detail + '，留意下一次续期检查', warning=True)


def reader():
    folder = Path.home() / '.local/state/lab-coder-read'
    hint = '请在 01 用已配置续期的运维账号核对'
    yield from observe('reader_schedule', '工作区读取自动续期', lambda: installation(folder), hint)
    yield from observe('reader_receipt', '工作区读取回执', lambda: receipt(folder), hint)
