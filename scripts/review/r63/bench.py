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
import zipfile


def install_probe(instance,info):
    package='r63_tiny'
    whl=instance.home/(package+'-1.0-py3-none-any.whl')
    dist=package+'-1.0.dist-info/'
    files={
        package+'.py':'proof=63\n',
        dist+'WHEEL':'Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n',
        dist+'METADATA':'Metadata-Version: 2.1\nName: r63-tiny\nVersion: 1.0\n',
    }
    files[dist+'RECORD']=''.join(name+',,\n' for name in [*files,dist+'RECORD'])
    with zipfile.ZipFile(whl,'x') as z:
        for filename,data in files.items():
            z.writestr(filename,data)
    begin=time.monotonic()
    subprocess.run([info.path/'bin/pip','install','--no-deps','--no-index','--no-cache-dir',whl],
                   stdout=subprocess.DEVNULL,timeout=60,check=True,env=instance._offline_env())
    return time.monotonic()-begin


def main():
    sys.path.insert(0,'/bench')
    import original
    import student_env as env
    for module in (original,env):
        print('Testing',module.__name__)
        run(module)


def run(env):
    home=Path('/blank')/env.__name__
    home.mkdir(mode=0o700)
    os.environ['HOME']=str(home)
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
        elapsed=start()-t
        print('reused',info.reused,'seconds',round(elapsed,3),'jupyter',info.jupyter,json.dumps(timing))
        if not warm:
            install=install_probe(instance,info)
            print('first install',round(install,3),'combined',round(elapsed+install,3))
        assert instance.execute('import r63_tiny,sys,pathlib;assert r63_tiny.proof==63 and '
                                'pathlib.Path(r63_tiny.__file__).is_relative_to(sys.prefix)').returncode==0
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
