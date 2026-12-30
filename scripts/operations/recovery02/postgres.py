"""PostgreSQL 18 readiness contract, shared by the exercise and the live StatefulSet."""

from datetime import datetime, timedelta
from pathlib import Path
import re
import runpy
import secrets

from . import kube
from .kube import require
from .readiness import PROBE

BACKUP = runpy.run_path(str(kube.OPS / 'platform-backup/backup.py'))
IMAGE = BACKUP['IMAGE']
DATABASES = BACKUP['DBS']
DB = 'postgres'
SCRATCH = '/tmp/lab-pg'
OPERATOR = 'recovery_operator'


def snapshot():
    """Read the backup job's exact, authenticated output. Never run retention from a drill."""
    b = BACKUP
    b['check_nas']()
    home = b['PG_HOME']
    name = b['read'](home / 'last-backup', 64).decode('ascii').strip()
    require(re.fullmatch(r'\d{8}T\d{12}\.aes', name), 'invalid PostgreSQL backup pointer')
    stamp = datetime.strptime(Path(name).stem, b['STAMP']).replace(tzinfo=b['TZ'])
    require(timedelta() <= datetime.now(b['TZ']) - stamp <= timedelta(hours=8), 'PostgreSQL backup stale')
    path = b['BASE'] / 'lab-pg-v1' / name
    require(path.resolve(strict=True) == path and path == max(path.parent.glob('*.aes')),
            'backup changed during inspection')
    key = b['read'](home / 'key', 32)
    require(len(key) == 32 and not (home / 'key').stat().st_mode & 0o077, 'unsafe backup key')
    parts = b['pg_parts'](b['decrypt'](key, path))
    print('PASS authenticated platform backup and inventory', name, flush=True)
    return name, parts


def trial_container():
    return {
        'name': DB, 'image': IMAGE, 'imagePullPolicy': 'Never', 'command': ['sleep', '1800'],
        'env': [{'name': 'POSTGRES_USER', 'value': OPERATOR},
                {'name': 'PGPASSFILE', 'value': SCRATCH + '/pgpass'}],
        'securityContext': {'runAsUser': 999, 'runAsGroup': 999, 'runAsNonRoot': True,
                            'readOnlyRootFilesystem': True, 'allowPrivilegeEscalation': False,
                            'capabilities': {'drop': ['ALL']}},
        'volumeMounts': [{'name': 'platform-pg', 'mountPath': '/tmp'}],
        'resources': {'requests': {'cpu': '100m', 'memory': '256Mi'},
                      'limits': {'cpu': '2', 'memory': '1100Mi'}}, 'readinessProbe': PROBE,
    }


class RestoredPlatform:
    """Only receives a reference to a verified, disposable Pod. All SQL is sent via stdin."""

    def __init__(self, exercise):
        self.exercise = exercise

    def run(self, *cmd, data=None, timeout=60):
        return self.exercise.execute(DB, 'env', 'PGHOST=' + SCRATCH, 'PGUSER=' + OPERATOR, *cmd,
                                     data=data, timeout=timeout)

    def sql(self, db, sql):
        return self.run('psql', '-qXAtw', '-d', db, '-v', 'ON_ERROR_STOP=1', data=sql.encode()).strip()

    def start(self, tcp):
        opts = "-c listen_addresses='" + ('127.0.0.1' if tcp else '') + "' -k " + SCRATCH + " -c shared_buffers=32MB"
        self.run('pg_ctl', '-D', SCRATCH + '/data', '-w', '-t', '30', '-l', SCRATCH + '/pg.log',
                 '-o', opts, 'start')

    def stop(self):
        self.run('pg_ctl', '-D', SCRATCH + '/data', '-w', '-m', 'fast', '-t', '30', 'stop')

    def restore(self, parts, *, cycle=True):
        # Do not open the TCP endpoint until the last database is restored.
        self.exercise.expect_endpoint(False)
        self.run('sh', '-ec', '''
            umask 077
            mkdir "$PGHOST"
            cat > "$PGHOST/password"
            printf "127.0.0.1:5432:postgres:%s:%s\\n" "$PGUSER" "$(cat "$PGHOST/password")" > "$PGPASSFILE"
            initdb -D "$PGHOST/data" -U "$PGUSER" --pwfile="$PGHOST/password" --locale=en_US.utf8 \
                --auth-local=trust --auth-host=scram-sha-256
            rm "$PGHOST/password"
        ''', data=secrets.token_hex(32).encode() + b'\n')
        self.start(False)
        self.run('psql', '-Xqw', '-v', 'ON_ERROR_STOP=1', '-d', 'postgres', data=parts['globals.sql'])
        for db, tables in DATABASES.items():
            self.run('pg_restore', '--exit-on-error', '--create', '-d', 'postgres',
                     data=parts[db + '.dump'], timeout=140)
            counts = self.sql(db, 'SELECT ' + ','.join(f'(SELECT count(*) FROM {name})' for name in tables))
            require(len(counts.split(b'|')) == len(tables) and int(counts.split(b'|')[0]) > 0,
                    'empty restored application database')
            print('PASS restored', db.split('_')[0], len(tables), 'core tables', flush=True)
        self.exercise.expect_endpoint(False)
        self.stop()
        self.start(True)
        self.exercise.expect_endpoint(True)
        if cycle:
            self.sql('template1', 'ALTER DATABASE postgres SET default_transaction_read_only=on')
            self.exercise.expect_endpoint(False)
            self.sql('template1', 'ALTER DATABASE postgres RESET default_transaction_read_only')
            self.exercise.expect_endpoint(True)
            self.stop()
            self.exercise.expect_endpoint(False)
            self.start(True)
            self.exercise.expect_endpoint(True)
            print('PASS EndpointSlice excluded absent, socket-only, read-only and stopped server, '
                  'then recovered without restarting the container', flush=True)
