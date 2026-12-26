"""Verify corrections against real disposable registration, directory and disk identities."""

import secrets

from local.openapi import validate


def correct(members, entry, name, *, interrupted=None):
    user, request_id = entry['username'], entry['request_id']
    path = '/' + request_id + '/display-name'
    request = dict(username=user, name_revision=1, display_name=name)
    validate('members', 'MemberNameChange', request)
    assert members('POST', dict(request, username='different'), 409, path)['details']['reason'] == 'changed'
    for invalid in ('', '@', '甲' * 65):
        assert (
            members('POST', dict(request, display_name=invalid), 400, path)['details']['reason']
            == 'display_name'
        )
    if interrupted:
        # Keycloak has acknowledged the update. Interrupt only the final
        # database transaction, then resume with a fresh roster query.
        interrupted(True)
        try:
            members('POST', request, 503, path)
        finally:
            interrupted(False)
        pending = next(r for r in members('GET')['items'] if r['username'] == user)
        assert pending['display_name'] == entry['display_name']
        assert pending['pending_display_name'] == name and pending['name_revision'] == 1
        assert (
            members('POST', dict(request, display_name='另一个姓名'), 409, path)['details']['reason']
            == 'name_changed'
        )

    result = members('POST', request, 200, path)
    assert validate('members', 'MemberNameResult', result) == dict(display_name=name, name_revision=2)
    assert members('POST', request, 200, path) == result
    assert (
        members('POST', dict(request, display_name='旧表单'), 409, path)['details']['reason']
        == 'name_changed'
    )
    current = next(r for r in members('GET')['items'] if r['username'] == user)
    assert (
        current['display_name'] == name
        and current['name_revision'] == 2
        and 'pending_display_name' not in current
    )
    replay = members('POST', dict(entry, password=secrets.token_hex(12)), 200)
    assert replay['replayed'] and replay['display_name'] == entry['display_name']
    print('PASS managed display name, stale edits and original creation replay', current['stage'])


def audit(read):
    all_events = validate('public', 'AuditList', read('?limit=100'))
    updated = validate('public', 'AuditList', read('?action=member.name.updated'))['items']
    changes = [event for event in all_events['items'] if event['action'].startswith('member.name.')]
    assert len(updated) == 2 and all(event['action'] == 'member.name.updated' for event in updated)
    assert len(changes) == 4
    assert sum('subject_id' in event for event in updated) == 1
    for event in changes:
        assert not set(event).intersection({'reason', 'old_state', 'new_state'})
    print('PASS audit vocabulary, exactly two revisions and no name history in events')
