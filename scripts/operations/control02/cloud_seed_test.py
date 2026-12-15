"""Disposable seed test on 02. Synthetic data in RAM, no NAS mounts or live service."""
import json
from pathlib import Path
import runpy
import secrets
import tempfile

u=runpy.run_path(str(Path(__file__).with_name('cloud_cutover.py')))
k=u['k']
execute=u['t']['execute']


def main():
    name='cloud-seed-test-'+secrets.token_hex(4)
    obj=u['seed_spec'](name)
    spec=obj['spec']
    for vol in spec['volumes']:
        if vol['name']=='db-tmp':
            vol['emptyDir']['sizeLimit']='300Mi'
        if vol['name'] in ('html','db'):
            vol.pop('persistentVolumeClaim')
            vol['emptyDir']={'medium':'Memory','sizeLimit':'400Mi'}
    u['check'](all('emptyDir' in v for v in spec['volumes']),'RAM only')
    k('create','-f','-',stdin=json.dumps(obj))
    try:
        k('wait','--for=condition=Ready','pod/'+name,'--timeout=90s')
        cmd="""set -eu
initdb -U postgres -D /tmp/source --auth-local=peer --auth-host=reject --no-locale -E UTF8 >/dev/null
export PGHOST=/trial/socket PGUSER=postgres PGDATABASE=postgres
pg_ctl -D /tmp/source -o "-k /trial/socket -c listen_addresses='' -c shared_buffers=32MB" -w start >/dev/null
trap 'pg_ctl -D /tmp/source -m fast -w stop >/dev/null' EXIT
psql -XAtw -v ON_ERROR_STOP=1 -c "$1" >/dev/null
sh -ec "$2" backup -w -Z0
"""
        tables=['oc_users','oc_storages','oc_mounts','oc_filecache']+['extra'+str(n) for n in range(50)]
        sql=''.join('CREATE TABLE '+table+' AS SELECT generate_series(1,'+str(n)+') AS id;'
                    for n,table in enumerate(tables,1))
        sql+="INSERT INTO extra49 SELECT generate_series(1,600000);"
        dump=u['daily']['verified_dump'](execute(name,'db',['sh','-ec',cmd,'source',sql,u['daily']['export_dump']]))
        u['check'](len(dump)>4097163,'seed too small for transport test')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'_data/config').mkdir(parents=True)
            u['seed'](name,dump,[54,1,2,3,4],root)
        execute(name,'db',['sh','-ec','test ! -f /trial/data/postmaster.pid && test ! -f /trial/input'])
        print('PASS private synthetic seed and clean shutdown')
    finally:
        k('delete','pod',name,'--timeout=60s')


if __name__=='__main__':
    main()
