"""Metadata for operators, queried with the Policy role and a bounded read-only transaction.

Callers provide a static aggregate SELECT. No input from a command line, URL
or user is interpolated. The caller pins the Kubernetes context.
"""

import json

EXEC = ('-n', 'lab-candidate-r8', 'exec')
PSQL = (
    'postgres-0',
    '--',
    'psql',
    '-qXAt',
    '-v',
    'ON_ERROR_STOP=1',
    '-U',
    'policy_candidate_role',
    '--no-password',
    '-d',
    'policy_candidate_r8',
)
READ = (*EXEC, *PSQL, '-c')


def read(k, sql):
    return json.loads(k(*READ, "BEGIN READ ONLY; SET LOCAL statement_timeout='3s';" + sql + ' ROLLBACK;'))
