"""Explicit rollback and activation paths for releases before the common contract."""

from . import pins as early
from .state import State

# Adjacent states change exactly one service or admission flag. Pausing new
# enrollments keeps all already accepted accounts under active management.
STATES = {
    'initial': State(early.LEGACY_CONTROLLER, early.LEGACY_API),
    'runtime': State(early.CONTROLLER, early.LEGACY_API),
    'policy': State(early.CONTROLLER, early.API),
    'enabled': State(early.CONTROLLER, early.API, True),
    'student-runtime': State(early.STUDENT_CONTROLLER, early.API, True),
    'student-api': State(early.STUDENT_CONTROLLER, early.STUDENT_API, True),
    'enrolled': State(early.STUDENT_CONTROLLER, early.STUDENT_API, True, True),
    'stable': State(early.STABLE_CONTROLLER, early.STUDENT_API, True, True),
    'daily': State(early.DAILY_CONTROLLER, early.STUDENT_API, True, True),
    'workspace': State(early.WORKSPACE_CONTROLLER, early.STUDENT_API, True, True),
    'paused': State(early.WORKSPACE_CONTROLLER, early.STUDENT_API, True),
    'daily-paused': State(early.DAILY_CONTROLLER, early.STUDENT_API, True),
    'gpu-runtime': State(early.GPU_CONTROLLER, early.STUDENT_API, True, True),
    'gpu-api': State(early.GPU_CONTROLLER, early.GPU_API, True, True),
    'gpu': State(early.GPU_CONTROLLER, early.GPU_API, True, True, True),
    'gpu-paused': State(early.GPU_CONTROLLER, early.GPU_API, True, False, True),
    'web-off': State(early.WEB_CONTROLLER, early.GPU_API, True, True, True),
    'web': State(early.WEB_CONTROLLER, early.GPU_API, True, True, True, web=True),
    'dav': State(early.DAV_CONTROLLER, early.GPU_API, True, True, True, web=True),
    'dav-web-off': State(early.DAV_CONTROLLER, early.GPU_API, True, True, True),
    'academic-initial': State(early.DAV_CONTROLLER, early.ACADEMIC_API, True, True, True, web=True),
    'academic': State(early.HISTORY_CONTROLLER, early.ACADEMIC_API, True, True, True, web=True),
    'academic-web-off': State(early.HISTORY_CONTROLLER, early.ACADEMIC_API, True, True, True),
    'personal-pilot': State(early.PILOT_CONTROLLER, early.ACADEMIC_API, True, True, True, web=True),
    'personal-initial': State(
        early.PERSONAL_INITIAL_CONTROLLER, early.ACADEMIC_API, True, True, True, web=True
    ),
    'personal': State(early.PERSONAL_CONTROLLER, early.ACADEMIC_API, True, True, True, web=True),
    'personal-web-off': State(early.PERSONAL_CONTROLLER, early.ACADEMIC_API, True, True, True),
    'members': State(early.PERSONAL_CONTROLLER, early.MEMBER_API, True, True, True, web=True),
    'members-web-off': State(early.PERSONAL_CONTROLLER, early.MEMBER_API, True, True, True),
    'members-v2': State(early.PERSONAL_CONTROLLER, early.MEMBER_V2_API, True, True, True, web=True),
    'members-v2-web-off': State(early.PERSONAL_CONTROLLER, early.MEMBER_V2_API, True, True, True),
    'account-runtime': State(early.ACCOUNT_CONTROLLER, early.MEMBER_V2_API, True, True, True, web=True),
    'account-pilot': State(
        early.ACCOUNT_CONTROLLER, early.ACCOUNT_API, True, True, True, web=True, trial=True
    ),
    'accounts': State(early.ACCOUNT_CONTROLLER, early.ACCOUNT_API, True, True, True, web=True),
    'accounts-web-off': State(early.ACCOUNT_CONTROLLER, early.ACCOUNT_API, True, True, True),
    'r87-runtime': State(early.R87_CONTROLLER, early.ACCOUNT_API, True, True, True, web=True),
    'r87': State(early.R87_CONTROLLER, early.R87_API, True, True, True, web=True),
    'r87-web-off': State(early.R87_CONTROLLER, early.R87_API, True, True, True),
    'r88': State(early.R88_CONTROLLER, early.R87_API, True, True, True, web=True),
    'r88-web-off': State(early.R88_CONTROLLER, early.R87_API, True, True, True),
    'r90': State(early.R88_CONTROLLER, early.R90_API, True, True, True, web=True),
    'r90-web-off': State(early.R88_CONTROLLER, early.R90_API, True, True, True),
}

# Pausing enrollment is independent of upgrading training. Explicit paths
# avoid accidentally allowing a downgrade when new states are added.
PATHS = (
    (
        'initial',
        'runtime',
        'policy',
        'enabled',
        'student-runtime',
        'student-api',
        'enrolled',
        'stable',
        'daily',
        'workspace',
        'gpu-runtime',
        'gpu-api',
        'gpu',
    ),
    ('daily', 'daily-paused', 'paused', 'workspace'),
    ('gpu', 'gpu-paused'),
    ('gpu', 'web-off', 'web', 'dav', 'dav-web-off'),
    ('dav', 'academic-initial', 'academic', 'academic-web-off'),
    ('academic', 'personal', 'personal-web-off'),
    ('personal-pilot', 'personal-initial', 'personal'),
    ('personal', 'members', 'members-web-off'),
    ('members', 'members-v2', 'members-v2-web-off', 'members-web-off'),
    ('members-v2', 'account-runtime', 'account-pilot', 'accounts', 'accounts-web-off'),
    ('accounts', 'r87-runtime', 'r87', 'r87-web-off'),
    ('r87', 'r88', 'r88-web-off'),
    ('r88', 'r90', 'r90-web-off'),
)
