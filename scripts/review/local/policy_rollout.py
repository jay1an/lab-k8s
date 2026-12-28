"""Read-only release checks on the disposable Policy database."""

import subprocess
import sys

from .isolated import ROOT

sys.path.insert(0, str(ROOT / 'scripts/operations'))
from policy_summary import READ
from r71 import service_compatibility as rollout
from r71.versions import STATES


def local_query(db):
    """Run the real read-only rollout queries against the isolated Policy."""

    def query(*args):
        assert args[:-1] == READ
        return subprocess.check_output(
            ['psql', '-XqAt', db['LAB_POLICY_TEST_DSN'], '-v', 'ON_ERROR_STOP=1', '-c', args[-1]],
            env=db,
            text=True,
            timeout=10,
        )

    return query


def check_enrollment(db, *, enrolled):
    query = local_query(db)
    for current, previous in (('student-api', 'student-runtime'), ('daily', 'stable')):
        try:
            rollout.check_move(query, STATES[current], STATES[previous])
        except RuntimeError as error:
            if not enrolled or 'enrolled CPU' not in str(error):
                raise
        else:
            assert not enrolled, 'rollback ignored managed homes'


def check_requests(db, *, paired):
    query = local_query(db)
    rollout.verify_requests(query)
    assert rollout.verify_member_schema(query) is False
    try:
        rollout.check_move(query, STATES['r90'], STATES['r88'])
    except RuntimeError as error:
        if not paired or 'paired' not in str(error):
            raise
    else:
        assert not paired, 'rollback must preserve simultaneous pending applications'
