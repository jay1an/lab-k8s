"""Measure only the disposable Python environment. No downloads or user data."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import time
import uuid


def main():
    sys.path.insert(0,'/bench')
    import student_env as env
    home=Path(os.environ['HOME'])
    home.mkdir(mode=0o700)
    os.chdir(home)
    start=time.monotonic
    workspace=str(uuid.uuid4())
    digest=sys.argv[1]
    wheels={Path('/usr/share/python-wheels')}
    if importlib.util.find_spec('ensurepip'):
        import ensurepip
        wheels.add(Path(ensurepip.__file__).parent/'_bundled')
    other=sysconfig.get_config_var('WHEEL_PKG_DIR')
    if other:
        wheels.add(Path(other))
    print(sys.version.split()[0],sys.executable,'available',sorted(str(p) for w in wheels for p in w.glob('*.whl')))
    for warm in (False,True):
        timing={}
        t=start()
        instance=env.StudentEnvironment(home,workspace,digest)
        timing['abi']=round(start()-t,3)
        def measured(name,fn):
            def call(*args,**kwargs):
                begin=start()
                result=fn(*args,**kwargs)
                timing.setdefault(name,[]).append(round(start()-begin,3))
                return result
            return call
        for name in ['_valid','_create_venv','_pip_version','_repair_pip_entry','_ensure_pip',
                     '_add_base_paths','_base_has_jupyter','_install_kernel','_write_manifest','_point_current']:
            setattr(instance,name,measured(name,getattr(instance,name)))
        info=instance.ensure()
        assert info.reused==warm
        print('reused',info.reused,'seconds',round(start()-t,3),'jupyter',info.jupyter,json.dumps(timing))
        for binary in (['python','-m','pip'],['pip'],['pip3']):
            output=subprocess.check_output([info.path/'bin'/binary[0],*binary[1:],'--version'],
                                           timeout=30,text=True,env=instance._offline_env())
            assert output.startswith('pip ') and str(info.path)+'/' in output
        print('pip',output.split()[1],'all three invocations OK')
        if info.jupyter:
            probe=instance.execute('import importlib.util;assert importlib.util.find_spec("ipykernel")')
            assert probe.returncode==0
    count=compiled=total=0
    for path in info.path.rglob('*'):
        if path.is_file() and not path.is_symlink():
            count+=1
            total+=path.stat().st_size
            compiled+=path.suffix=='.pyc'
    print('PASS fresh and reused',count,'files',compiled,'pyc',total,'bytes')


if __name__=='__main__':
    main()
