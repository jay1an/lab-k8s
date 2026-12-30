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


def verify_overview(get):
    """Compare the current roster and settled statements, without exporting identities.

    The portal uses one snapshot. This independent check performs later reads,
    so an account with a live interval on either read cannot be compared exactly.
    """
    from r74.academic import roster_rows
    data = get('/admin/gpu-credits')
    month = data['period']
    if data['simulated'] is not True or month != data['current_period']:
        raise ValueError('unexpected current period')
    roster = {v['subject']['coder_user_id']: v['subject'] for v in roster_rows(get)}
    members = {v['coder_user_id']: v for v in data['items']}
    if QA_OWNER not in roster or members.keys() != roster.keys() or len(members) != len(data['items']):
        raise ValueError('unexpected roster')
    totals = ('card_seconds', 'used_point_seconds', 'held_point_seconds', 'returned_point_seconds',
              'waived_point_seconds')
    checked = deferred = entries = 0
    for owner, row in members.items():
        subject = roster[owner]
        if (row['verification'] is not (owner == QA_OWNER)
                or row['display_name'] != subject.get('display_name', '')
                or any(row[key] != subject[key] for key in ('username', 'status', 'is_admin'))
                or row.get('academic_role') != subject.get('academic_role')):
            raise ValueError('account labels changed')
        bill, items = statement(get, owner, month)
        if row['open_count'] or any(item['state'] in ('starting', 'running') for item in items):
            deferred += 1
            continue
        fields = (*totals, 'monthly_credits', 'extra_credits', 'available_point_seconds', 'entry_count', 'review_count')
        allowance = (row['monthly_credits'] + row['extra_credits']) * 3600
        training = [item for item in items if item['source'] == 'training']
        if (any(row[key] != bill[key] for key in fields)
                or row['available_point_seconds'] != allowance - row['used_point_seconds'] - row['held_point_seconds']
                or any(row[key] != sum(item[key] for item in items) for key in totals)
                or row['review_count'] != sum(item['review'] for item in items)
                or row['training_count'] != len(training)
                or row['training_card_seconds'] != sum(item['card_seconds'] for item in training)):
            raise ValueError('overview differs from settled activity')
        checked += 1
        entries += len(items)
    return dict(period=month, simulated=True, accounts=len(members), checked_accounts=checked,
                deferred_accounts=deferred, checked_entries=entries, pending_students=len(data['pending_students']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument('--period', metavar='YYYY-MM')
    options.add_argument('--verify-overview', action='store_true', help='核对当月管理员总表及已结算账号的明细')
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
                result = verify_overview(get) if args.verify_overview else report(get, args.period)
    except (Exception, SystemExit):
        sys.exit('未生成统计。请检查月份、管理员登录和账表完整性，稍后重试。')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
