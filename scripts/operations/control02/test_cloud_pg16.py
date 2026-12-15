"""Exercise the actual trial DB shell against local, isolated PostgreSQL 16 binaries."""
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest

trial = runpy.run_path(str(Path(__file__).with_name('cloud_trial_target.py')))


class PostgresTrial(unittest.TestCase):
    def test_pg16_restore(self):
        if not shutil.which('pg_restore') or not subprocess.check_output(
                ['pg_restore', '--version']).startswith(b'pg_restore (PostgreSQL) 16.'):
            self.skipTest('PostgreSQL 16 binaries required in PATH')
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            root = Path(tmp)
            source = root/'source'
            (root/'socket').mkdir()
            env = {k:v for k,v in os.environ.items() if not k.startswith('PG')}
            env.update(PGHOST=tmp, PGUSER='postgres', PGDATABASE='postgres')
            def run(*args):
                return subprocess.run(args, env=env, check=True, timeout=45,
                                      stdout=subprocess.DEVNULL, cwd=tmp)
            run('initdb','-U','postgres','-D',str(source),'-A','trust','--no-locale','-E','UTF8')
            run('pg_ctl','-D',str(source),'-l',str(root/'source.log'),'-o',
                f"-k {tmp} -c listen_addresses='' -c shared_buffers=32MB",'-w','start')
            try:
                for n, table in enumerate(('oc_users','oc_storages','oc_mounts','oc_filecache'), 1):
                    run('psql','-XAtw','-v','ON_ERROR_STOP=1','-c',
                        f'CREATE TABLE {table} AS SELECT generate_series(1,{n}) AS id')
                run('pg_dump','-Fc','-f',str(root/'input'))
            finally:
                run('pg_ctl','-D',str(source),'-m','immediate','stop')
            (root/'stop').touch()
            try:
                run('sh','-ec',trial['db_script'].replace('/trial/',tmp+'/'))
                self.assertEqual((root/'counts').read_text().split(), ['4','1','2','3','4'])
                self.assertFalse((root/'data/postmaster.pid').exists())
            finally:
                if (root/'data/postmaster.pid').exists():
                    run('pg_ctl','-D',str(root/'data'),'-m','immediate','stop')


if __name__ == '__main__':
    unittest.main()
