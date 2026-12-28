"""Check publication facts against the actual draft, filters, and ledger in a local Cloud."""
import json

from .paper_checks import check


def verify_metadata(app, student, admin, paper):
    url = '/papers/' + paper['id']
    path = app.root / 'papers/papers' / (paper['id'] + '.json')

    def check_year(record, expected):
        date = '2024-02-29' if expected else None
        check((record['year'], record['publishedAt']) == (expected, date), 'wrong publication facts')
        selection = {'title': paper['title'], 'year': '2024'}
        matches = student.call('/papers', params=selection)
        ledger = admin.call('/exports', {**selection, 'type': 'ledger'}, status=202)
        check(matches['total'] == ledger['count'] == int(expected is not None), 'year filter and ledger disagree')

    for data in (
        {'title': ['wrong shape']}, {'publicationStatus': 'other'},
        {'authors': [['not a name']]}, {'missingReasons': 'untyped'},
        {'publicationStatus': 'published', 'publishedAt': ['2024-02-29']},
        {'publicationStatus': 'published', 'publishedAt': '2023-02-29'},
        {'publicationStatus': 'published', 'publishedAt': '2024-02-29T08:00:00Z'},
    ):
        for route in ('/papers', url + '/save'):
            before = path.read_bytes()
            response = student.web.post(student.api + route, json={
                'title': '格式测试', 'revision': paper['revision'], **data,
            }, timeout=15, allow_redirects=False)
            check(response.status_code == 400 and response.json()['error']['code'] == 'validation_failed',
                  f'{route} accepted malformed metadata')
            check(path.read_bytes() == before, 'invalid metadata advanced revision')

    published = student.act(paper, 'save', 'draft', publicationStatus='published',
                            publishedAt='2024-02-29', year=2026)
    check_year(published, 2024)
    partial = student.act(published, 'save', 'draft', notes='补充说明')
    check(partial['publishedAt'] == '2024-02-29', 'unrelated edit cleared publication date')
    planned = student.act(partial, 'save', 'draft', publicationStatus='planned')
    check_year(planned, None)
    check(json.loads(path.read_bytes())['publishedAt'] is None, 'hidden date was persisted')

    # A record written by an older client. Reads must never rewrite it or revive the date.
    legacy = json.loads(path.read_bytes())
    legacy.update(year=2026, publishedAt='2024-02-29')
    for value in (legacy, {**legacy, 'publicationStatus': 'published', 'publishedAt': ['malformed']}):
        path.write_text(json.dumps(value))
        old = path.read_bytes()
        check_year(student.call(url), None)
        check(old == path.read_bytes(), 'read changed a legacy draft')
    path.write_text(json.dumps(legacy))
    incomplete = student.act(planned, 'save', 'draft', publicationStatus='published')
    check(incomplete['publishedAt'] is None, 'legacy hidden date silently restored')
    blocked = student.web.post(student.api + url + '/submit', data={'revision': incomplete['revision']},
                               timeout=15, allow_redirects=False)
    check(blocked.status_code == 400 and blocked.json()['error']['code'] == 'published_at_required',
          'incomplete date must prevent submission')
    student.act(incomplete, 'save', 'draft', publishedAt='2024-02-29')
    print('PASS invalid metadata rejected, partial edit, hidden date, leap day and ledger filters')
