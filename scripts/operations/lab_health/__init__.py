"""Read-only, independent observations. Never print exception bodies or identities."""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Iterable, Literal

from r71.versions import PORTAL_DIGEST, PORTAL_REVISION, PORTAL_SERIES

PORTAL_HASH = PORTAL_DIGEST.removeprefix('manifest:')
PORTAL = f'portal-{PORTAL_SERIES}-{PORTAL_HASH[:12]}'


@dataclass(frozen=True)
class Result:
    key: str
    label: str
    status: Literal['ok', 'warn', 'fail']
    detail: str


def check(key, label, condition, success, problem, *, warning=False):
    if condition:
        return Result(key, label, 'ok', success)
    return Result(key, label, 'warn' if warning else 'fail', problem)


def count_groups(counts, groups):
    """Every record in a read-only summary must belong to exactly one known group."""
    if (not isinstance(counts, dict) or counts.keys() != {'total', *groups}
            or any(type(n) is not int or n < 0 for n in counts.values())
            or sum(counts[k] for k in groups) != counts['total']):
        raise ValueError('inconsistent summary counts')


def age_seconds(iso, now=None):
    """Reject missing, invalid and future times instead of reporting freshness."""
    try:
        stamp = datetime.fromisoformat(iso.replace('Z', '+00:00'))
        age = ((now or datetime.now(timezone.utc)) - stamp).total_seconds()
        return age if age >= -5 else float('inf')
    except (ValueError, TypeError, AttributeError, OverflowError):
        return float('inf')


def observe(key: str, label: str, inspect: Callable[[], Iterable[Result]],
            hint: str | Callable[[Exception], str]):
    """Partial failure in one service must not hide the other results."""
    try:
        yield from inspect()
    except Exception as error:
        # CLI errors may include private filesystem paths or live objects.
        message = hint(error) if callable(hint) else hint
        yield Result(key, label, 'fail', f'{message}（{type(error).__name__}）')
