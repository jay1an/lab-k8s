import hashlib,os,sys,subprocess,json,time,shutil
from pathlib import Path
mode,name,sha=sys.argv[1:]
stage='activation'
try:
    env=Path(os.environ['VIRTUAL_ENV'])
    assert Path(sys.prefix).samefile(env) and env.parents[1].name==os.environ['CODER_WORKSPACE_ID']
    assert env.parent.name==os.environ['LAB_ENV_IMAGE_DIGEST'][7:]
    assert Path(shutil.which('pip')).parent.samefile(env/'bin')
    assert subprocess.check_output(['pip','--version'])==subprocess.check_output([sys.executable,'-m','pip','--version'])
    stage='wheel'
    wheel=Path('mpmath-1.4.1-py3-none-any.whl')
    assert hashlib.sha256(wheel.read_bytes()).hexdigest()==sha
    if mode=='install':
        subprocess.run(['pip','install','--no-index','--no-cache-dir','--find-links','.','mpmath==1.4.1','--ignore-installed'],check=True,timeout=45)
    stage='python'
    code=f'import sys,mpmath,pathlib;assert pathlib.Path(sys.prefix).samefile({str(env)!r}) and mpmath.__version__=="1.4.1" and pathlib.Path(mpmath.__file__).resolve().is_relative_to(pathlib.Path(sys.prefix).resolve());assert mpmath.sqrt(49)==7'
    exec(code)
    if os.getenv('EXPECTED_GPUS')=='1':
        stage='cuda'
        code+=';import torch;assert torch.cuda.is_available();x=torch.tensor([3.],device="cuda",requires_grad=True);(x*x).sum().backward();assert x.grad.item()==6'
        exec(code)
    stage='notebook'
    from jupyter_client import KernelManager
    kernel=KernelManager(kernel_name='python3')
    kernel.start_kernel()
    try:
        c=kernel.blocking_client()
        c.start_channels()
        try:
            c.wait_for_ready(timeout=25)
            result=c.execute(code,reply=True,timeout=30)
            assert result['content']['status']=='ok'
        finally:c.stop_channels()
    finally:kernel.shutdown_kernel(now=True)
    stage='server'
    from urllib.request import build_opener,ProxyHandler
    for _ in range(20):
        paths=list(Path('/tmp/jupyter-runtime').glob('jpserver-*.json'))
        if paths: break
        time.sleep(1)
    info=json.loads(paths[0].read_text())
    url='http://127.0.0.1:18888'+info['base_url']+'api/kernelspecs'
    data=json.load(build_opener(ProxyHandler({})).open(url,timeout=10))
    selected=data['kernelspecs'][data['default']]['spec']['argv'][0]
    assert Path(selected).parent.samefile(env/'bin')
except Exception as e:
    print('R53_ERROR_'+stage+'_'+type(e).__name__,flush=True)
    raise
print('R53_PASS_'+mode,flush=True)
