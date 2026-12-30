"""Read-only, anonymous GPU simulation calibration. No session or row files."""

import argparse
from contextlib import redirect_stdout
from datetime import datetime
import json
from pathlib import Path
from statistics import median
import sys
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verification_accounts import QA_OWNER, select


def distribution(values):
    """Nearest-rank p90, with no invented measurements for an empty cohort."""
    if not values:
        return {'samples': 0}
    ordered = sorted(values)
    return {'samples': len(ordered), 'median': round(median(ordered), 3),
            'p90': round(ordered[(9 * len(ordered) - 1) // 10], 3)}


def statement(get, owner, period):
    # Only use the first page for monthly totals. Further pages contribute
    # individual queue samples. Never multiply totals by the number of pages.
    target = '/me' if owner is None else '/admin/users/' + owner
    route = target + '/gpu-credits?'
    query = {'period': period}
    seen, cursors, items = set(), set(), []
    first = None
    while True:
        page = get(route + urlencode(query))
        if page['simulated'] is not True or page['period'] != period:
            raise ValueError('unexpected statement')
        if first is None:
            first = page
        if page['entry_count'] != first['entry_count']:
            raise ValueError('activity changed during pagination')
        for row in page['items']:
            key = (row['source'], row['id'])
            if key in seen:
                raise ValueError('repeated GPU run')
            seen.add(key)
            items.append(row)
        cursor = page.get('next_cursor')
        if not cursor:
            if len(seen) != first['entry_count']:
                raise ValueError('incomplete GPU history')
            return first, items
        if cursor in cursors or not page['items']:
            raise ValueError('invalid GPU cursor')
        cursors.add(cursor)
        query['cursor'] = cursor


def summarize(records):
    hours = []
    single, multi = [], []
    usage = held = waived = seconds = reviews = active = runs = over = 0
    for totals, items in records:
        if not items:
            continue
        seconds += totals['card_seconds']
        hours.append(totals['card_seconds'] / 3600)
        usage += totals['used_point_seconds']
        held += totals['held_point_seconds']
        waived += totals['waived_point_seconds']
        reviews += totals['review_count']
        # An active hold is not actual usage, even in the simulation.
        over += totals['used_point_seconds'] > (totals['monthly_credits'] + totals['extra_credits']) * 3600
        runs += len(items)
        for row in items:
            active += row['state'] in ('starting', 'running')
            if row['source'] == 'training':
                (single if row['cards'] == 1 else multi).append(row['queue_seconds'])
    return dict(runs=runs, open_runs=active, review_count=reviews,
                accounts_over_allowance=over, card_hours=round(seconds / 3600, 3),
                card_hours_per_participant=distribution(hours),
                used_points=round(usage / 3600, 3), held_points=round(held / 3600, 3),
                waived_points=round(waived / 3600, 3),
                single_queue_seconds=distribution(single), multi_queue_seconds=distribution(multi))


def report(get, period):
    from r74.academic import roster_rows
    owners = [row['subject']['coder_user_id'] for row in roster_rows(get)]
    if QA_OWNER not in owners:
        raise ValueError('missing QA account')
    if not period:
        period = get('/me/gpu-credits')['current_period']
    if datetime.strptime(period, '%Y-%m').strftime('%Y-%m') != period:
        raise ValueError('invalid period')
    return dict(period=period, simulated=True,
                regular=summarize(statement(get, owner, period) for owner in owners if owner != QA_OWNER),
                qa=summarize([statement(get, QA_OWNER, period)]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--period', metavar='YYYY-MM')
    args = parser.parse_args()
    try:
        # The shared login helper prints a verification handle. Suppress it
        # here so the JSON report can be kept without any account names.
        with redirect_stdout(None):
            import exchange_pilot as auth
            with auth.login(select('admin', auth)) as session:
                def get(path):
                    response = session.get(auth.base + auth.platform + path, timeout=20, allow_redirects=False)
                    if response.status_code != 200:
                        raise ValueError('statement unavailable')
                    return response.json()
                result = report(get, args.period)
    except (Exception, SystemExit):
        sys.exit('未生成统计。请检查月份、管理员登录和账表完整性，稍后重试。')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
