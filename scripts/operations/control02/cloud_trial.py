"""Replay the verified online batches over an SSH pipe. Run as jay1an on 01."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import shlex
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
cloud = runpy.run_path(str(here/'cloud_rehearsal.py'))
b, require = cloud['b'], cloud['require']


def send():
    require(os.geteuid() == 0 and os.uname().nodename == 'lab-control-01' and
            not sys.stdout.isatty(), 'operator pipe required')
    b['check_nas']()
    master = b['read'](b['ETCD_HOME']/'key', 32)
    require(len(master) == 32, 'missing recovery key')

    def batch(kind, stamp, prefix):
        folder = b['BASE']/('lab-cloud-'+kind+'-v1')/stamp
        require(folder.resolve(strict=True) == folder, 'unexpected snapshot path')
        key = cloud['derive'](master, prefix+stamp)
        return folder, key, json.loads(b['decrypt'](key, folder/'manifest.aes'))

    app, ak, a = batch('rehearsal', '20261215T151238860344', '')
    files, fk, f = batch('files', '20261215T151611822500', 'files-')
    db = b['decrypt'](ak, app/'db.aes')
    require(hashlib.sha256(db).hexdigest() == a['db'] and db.startswith(b'PGDMP') and
            a['counts'] == [145,5,16,31,560] and f['count'] == 565, 'unexpected batch')
    header = dict(db=[len(db), a['db']], app=a['app'], files=f['files'])
    out = sys.stdout.buffer
    out.write(json.dumps(header).encode()+b'\n')
    out.write(db)
    cloud['recover'](app, ak, 'app', a['app'], out)
    cloud['recover'](files, fk, 'files', f['files'], out)
    out.write(b'END\n')
    out.flush()


def remote_script(accept):
    code = (here/'cloud_trial_target.py').read_text()
    if accept:
        helpers = (here/'cloud_accept_target.py').read_text()
        code = code.replace('# OPTIONAL_ACCEPTANCE', helpers)
    return code


def main(web=False, accept=False):
    runpy.run_path(str(here/'stage.py'))['preflight']()
    subprocess.run(['sudo','-v'], check=True)
    with tempfile.TemporaryDirectory(prefix='cloud-trial-') as tmp:
        ssh = ['ssh','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-S',tmp+'/master']
        host = 'jay1an@192.168.1.206'
        subprocess.run(ssh+['-MNf',host], check=True)
        try:
            remote = ssh+['-T','-o','BatchMode=yes',host]
            subprocess.run(remote+['test "$(hostname -s)" = lab-control-02 && '
                                   'test "$(cat /etc/machine-id)" = 06ad7c7d67d14b999bf0a196f0142435 && '
                                   'sudo -n true'], check=True)
            cmd = shlex.join(['sudo','-n','/usr/bin/python3','-IB','-c',
                              remote_script(accept)]+(['--accept'] if accept else ['--web'] if web else []))
            with subprocess.Popen(['sudo','-n','/usr/bin/python3','-IB',str(Path(__file__).resolve()),
                                   '--send'], stdout=subprocess.PIPE) as src:
                if accept:
                    runpy.run_path(str(here/'cloud_accept.py'))['exchange'](remote+[cmd],src)
                    return
                with subprocess.Popen(remote+[cmd], stdin=src.stdout) as dst:
                    src.stdout.close()
                    require(dst.wait() == 0, '02 rehearsal incomplete')
                require(src.wait() == 0, '01 stream incomplete')
        finally:
            subprocess.run(ssh+['-O','exit',host],check=False)


if __name__ == '__main__':
    try:
        if sys.argv[1:] == ['--send']:
            send()
        elif sys.argv[1:] in ([], ['--web'], ['--accept']):
            main(bool(sys.argv[1:]), sys.argv[1:] == ['--accept'])
        else:
            raise SystemExit('Expected --web or --accept')
    except Exception as exc:
        raise SystemExit(str(exc) if type(exc) == RuntimeError else type(exc).__name__) from None
