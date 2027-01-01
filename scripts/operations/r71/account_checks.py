"""Check the installed contracts through real, read-only student and admin sessions."""

import training_catalog
from r71 import rollout_tools
from r71 import service_compatibility as compatibility
from r71.cluster_checks import read, verify_templates
from r71.versions import MEMBER_V2_API, TEMPLATES, training_source
from r74.academic import roster_rows
from release_bundle import require
from verification_accounts import release_profiles


def verify_api(state, *, idle=False, check_accounts=False, leaving_members=False, leaving_services=False):
    """Read only assignment metadata and status. Do not display commands or logs."""
    svc = rollout_tools.services()
    members = svc.members
    identity = svc.p.identity
    base = svc.p.platform
    actors = release_profiles(identity, members)
    # Authenticate once per actor for all checks in a pass. Do not retain
    # credentials or share a login between accounts or across the rollout.
    if check_accounts:
        catalog = svc.pin.catalog
        expected = catalog.public_items(catalog.catalog(TEMPLATES))
    for profile, actor in actors.items():
        owner = actor['coder_user_id']
        has_exchange = owner in members
        enabled = has_exchange or (state.account_training and profile == 'admin')
        with svc.tpl.w.login(actor) as session:

            def get(path):
                return identity.api(session, base + path)

            subject = get('/me')['subject']
            require(subject['coder_user_id'] == owner, 'unexpected owner')
            if state.gpu_overview:
                verify_gpu_overview(session, identity.base + base, get, profile == 'admin', svc.owner)
            if state.gpu_history:
                verify_gpu_history(session, identity.base + base, get, profile == 'admin')
            if state.resource_templates:
                verify_statement(get, profile == 'admin', svc.owner)
            if state.academic and owner == svc.owner:
                require(subject.get('academic_role') == 'student', 'navigation projection missing for QA')
            if check_accounts:
                if owner == svc.owner:
                    verify_templates(session)
                svc.pin.verify_actor(actor, session, expected)
            if state.members:
                response = session.get(
                    identity.base + base + '/admin/members', timeout=12, allow_redirects=False
                )
                if profile == 'admin':
                    verify_members(
                        state,
                        response,
                        get,
                        subject,
                        leaving_members=leaving_members,
                        leaving_services=leaving_services,
                    )
                else:
                    require(response.status_code == 403, 'student must not receive the registration list')
            if state.supports_students:
                suffix = '/admin/users/' + svc.owner + '/onboarding'
                if profile == 'admin':
                    require(
                        get(suffix) == dict(stage='blocked', reason='existing_setup'),
                        'existing QA account must not be re-enrolled',
                    )
                else:
                    r = session.get(identity.base + base + suffix, timeout=12, allow_redirects=False)
                    require(r.status_code == 403, 'student must not receive setup information')
            verify_training_scope(state, get, profile, has_exchange, enabled)
            if owner == svc.owner:
                require(
                    get('/gpu-types')['tiers']['standard'].get('available') is not None,
                    'GPU inventory stale',
                )
                get('/workspaces')
                get('/resources/snapshot')
            r = session.get(
                identity.base + base + '/training/jobs?limit=1', timeout=12, allow_redirects=False
            )
            verify_history(r, enabled, idle)
    if idle:
        for kind in ('jobs', 'pods'):
            require(not read(kind, '-A', '-l', 'lab.example/training-id')['items'], 'wait for task cleanup')
    print(
        'PASS portal APIs, training and volume scopes, exchange admission',
        state.enabled,
        'checked idle',
        idle,
    )


def verify_statement(get, admin, qa):
    statement = get('/me/gpu-credits')
    require(
        statement.get('simulated') is True
        and statement.get('period') == statement.get('current_period')
        and isinstance(statement.get('items'), list)
        and statement.get('points_per_hour', {}).get('tesla-t4-16gb') == 1,
        'GPU simulation unavailable',
    )
    if admin:
        require(
            isinstance(get('/admin/resource-templates').get('items'), list),
            'resource template directory unavailable',
        )
        other = get('/admin/users/' + qa + '/gpu-credits')
        require(other.get('simulated') is True, 'admin GPU simulation unavailable')
        print('PASS resource templates and simulated personal/admin statements')


def verify_members(state, response, get, subject, *, leaving_members, leaving_services):
    owner = subject['coder_user_id']
    require(response.status_code == 200, 'member directory unavailable')
    result = response.json()
    require(
        result['enabled'] and {p['key'] for p in result['profiles']} == {'starter', 'research'},
        'member setup unavailable',
    )
    if state.member_names:
        compatibility.verify_member_rows(result['items'])
    if state.services:
        directory = result['services']
        require(
            directory['advisors_available']
            and isinstance(directory['advisors'], list)
            and isinstance(directory['students'], list),
            'student services unavailable',
        )
        if state.per_task_training:
            compatibility.verify_directory(directory)
        if leaving_services:
            require(not directory['students'], 'keep student services for registered accounts')
        print('PASS student services, verified advisor directory', len(directory['advisors']))
    if state.api == MEMBER_V2_API or state.services:
        roster = [row['subject'] for row in roster_rows(get) if row['subject']['coder_user_id'] == owner]
        details = get('/admin/users/' + owner)
        if state.managed_gpu_access:
            require(
                details.get('gpu_access_managed') is False,
                'platform administrator should not have a student GPU plan',
            )
        detail = details['subject']
        require(
            len(roster) == 1
            and detail['coder_user_id'] == owner
            and all(row.get('is_admin') is True for row in (subject, roster[0], detail)),
            'inconsistent platform administrator status',
        )
        print('PASS session, roster and member detail agree on platform administrator')
    if leaving_members:
        # The previous binary cannot resume a registration or
        # honor a pending choice of student plan at first login.
        require(
            all(row['stage'] == 'linked' for row in result['items']),
            'finish pending registrations before downgrading member management',
        )


def verify_training_scope(state, get, profile, has_exchange, enabled):
    caps = get('/training/capabilities')
    require(
        caps['enabled'] is enabled and caps.get('exchange', False) is (has_exchange and state.enabled),
        'training capabilities changed',
    )
    require(
        caps.get('resume', False) is (enabled and state.hardware and state.resume_training),
        'unexpected training checkpoint capability',
    )
    require(('profiles' in caps) is (enabled and state.hardware), 'unexpected GPU selection scope')
    if enabled and state.hardware:
        require(
            training_catalog.matches(caps, training_source(state.api)),
            'uncertified training profile',
        )
    access = get('/me/storage-access')
    require(
        access['exchange_bytes'] == (10 << 30 if has_exchange else 0)
        and access['datasets'] is (profile in ('a', 'b'))
        and access['models'] is access['datasets'],
        'unexpected storage access',
    )
    if state.per_task_training:
        require(
            access.get('cloud_exchange') is has_exchange and access.get('projects') is has_exchange,
            'unexpected legacy drive projection',
        )
        require(
            caps.get('examples', []) == (['linear'] if enabled else []),
            'unexpected training examples',
        )


def verify_history(response, enabled, idle):
    require(response.status_code == (200 if enabled else 404), 'training history scope')
    if enabled:
        records = response.json()['items']
        require(
            len(records) <= 1
            and all(not ({'owner_id', 'exchange_ref', 'log_tail'} & row.keys()) for row in records),
            'training history shape',
        )
        if idle:
            require(
                all(row['status'] in ('succeeded', 'failed', 'timed_out', 'cancelled') for row in records),
                'wait for queued or active tasks',
            )


def verify_gpu_overview(session, base, get, admin, qa):
    """Require a complete live inventory and a single marked QA row at rollout."""
    if not admin:
        for path in ('/admin/gpu-credits', '/admin/gpu-activity'):
            r = session.get(base + path, timeout=12, allow_redirects=False)
            require(r.status_code == 403, 'student must not receive GPU reports')
        return
    report = get('/admin/gpu-credits')
    owners = [row['coder_user_id'] for row in report['items']]
    marked = [row['coder_user_id'] for row in report['items'] if row['verification']]
    require(
        report['simulated'] is True
        and report['period'] == report['current_period']
        and len(owners) == len(set(owners))
        and marked == [qa],
        'unexpected GPU report scope',
    )
    view = get('/admin/gpu-activity')
    nodes = (view['cluster'] or {}).get('nodes')
    require(
        isinstance(view['queue'], list)
        and nodes
        and any(n['allocatable'] for n in nodes)
        and all(n['allocated'] is not None for n in nodes),
        'GPU allocation snapshot unavailable',
    )
    print('PASS simulated GPU overview, QA label and live allocations')


def verify_gpu_history(session, base, get, admin):
    """Do not require a completed sampling interval on a first installation."""
    path = '/admin/gpu-history'
    if not admin:
        response = session.get(base + path, timeout=12, allow_redirects=False)
        require(response.status_code == 403, 'student must not receive GPU history')
        return
    for grain, size in (('hour', 24), ('day', 14), ('week', 12), ('month', 12)):
        history = get(f'{path}?grain={grain}')
        require(
            history['grain'] == grain
            and len(history['buckets']) == size
            and isinstance(history['users'], list),
            'incomplete history projection',
        )
        for key in ('capacity_ms', 'measured_ms', 'allocation_known_ms', 'assigned_ms'):
            require(
                history['selection'][key] == sum(row[key] for row in history['buckets']),
                'inconsistent GPU timeline',
            )
    print('PASS hourly, daily, weekly and monthly GPU history; admin only')
