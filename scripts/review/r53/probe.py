"""Run as the R44 member inside the CPU workspace, via official Coder PTY."""
import hashlib,json,os,re,shutil,subprocess,sys
from pathlib import Path

mode,name,sha=sys.argv[1:]
assert os.getuid()==31101 and Path.home()==Path('/home/r44qaabf396')
assert re.fullmatch('r53-[a-f0-9]{12}',name)
base=Path.home()/name
env=base/'env'
python=env/'bin/python'
wheel=Path('/exchange')/name/'mpmath-1.4.1-py3-none-any.whl'
def cmd(*args):
    subprocess.run(args,check=True,timeout=45)
if mode=='install':
    base.mkdir(mode=0o700)
    assert hashlib.sha256(wheel.read_bytes()).hexdigest()==sha
    cmd(sys.executable,'-m','venv',env)
    cmd(python,'-m','pip','install','--no-index','--no-deps','--no-cache-dir','--find-links',wheel.parent,'mpmath==1.4.1')
    site=next((env/'lib').glob('python*/site-packages'))
    import ipykernel
    libs=Path(ipykernel.__file__).resolve().parents[1]
    assert libs.is_relative_to('/opt/jupyterlab')
    (site/'lab-base.pth').write_text(str(libs)+'\n')
    with (base/'requirements.txt').open('x') as f:
        subprocess.run([python,'-m','pip','freeze','--path',site],stdout=f,check=True)
    cmd(python,'-m','ipykernel','install','--prefix',base,'--name',name)
assert base.is_dir() and not base.is_symlink()
if mode=='clean':
    shutil.rmtree(base)
else:
    assert 'mpmath==1.4.1' in (base/'requirements.txt').read_text()
    test=f'import mpmath,sys;assert sys.prefix=={str(env)!r} and mpmath.__version__=="1.4.1" and mpmath.__file__.startswith(sys.prefix+"/");assert mpmath.sqrt(49)==7'
    cmd(python,'-c',test)
    os.environ['JUPYTER_PATH']=str(base/'share/jupyter')
    from jupyter_client import KernelManager
    km=KernelManager(kernel_name=name)
    km.start_kernel()
    try:
        client=km.blocking_client()
        client.start_channels()
        try:
            client.wait_for_ready(timeout=20)
            reply=client.execute(test,reply=True,timeout=15)
            assert reply['content']['status']=='ok'
        finally:
            client.stop_channels()
    finally:
        km.shutdown_kernel(now=True)
print('R53_PASS_'+mode,flush=True)
