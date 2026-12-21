import os,sys,subprocess,pathlib,shutil,time
stage='activation'
try:
    mode,gpu=sys.argv[1:]
    env=pathlib.Path(os.environ['VIRTUAL_ENV'])
    assert env.samefile(sys.prefix) and pathlib.Path(shutil.which('pip')).parent.samefile(env/'bin')
    assert os.environ['PIP_INDEX_URL']=='https://lab-python-index.lab-python-index.svc.cluster.local:8443/simple/'
    if mode=='metadata':
        assert os.path.ismount('/exchange')
        subprocess.run(['pip','index','versions','boltons','--no-cache-dir','--retries','1','--timeout','12'],check=True,timeout=35)
        print('R54_PASS_'+mode,flush=True)
        sys.exit(0)
    if mode=='install':
        stage='pip'
        subprocess.run(['pip','install','boltons==24.0.0','python-slugify==8.0.4'],check=True,timeout=58)
    stage='imports'
    code='from slugify import slugify;import boltons,text_unidecode,sys,pathlib;assert slugify("Lab online")=="lab-online";assert pathlib.Path(boltons.__file__).resolve().is_relative_to(pathlib.Path(sys.prefix).resolve())'
    if gpu=='1':code+=';import torch;assert torch.cuda.is_available() and torch.ones(2,device="cuda").sum().item()==2'
    exec(code)
    stage='kernel'
    from jupyter_client import KernelManager
    km=KernelManager(kernel_name='python3')
    km.start_kernel()
    try:
        c=km.blocking_client()
        c.start_channels()
        try:
            c.wait_for_ready(timeout=20)
            assert c.execute(code,reply=True,timeout=20)['content']['status']=='ok'
        finally:c.stop_channels()
    finally:km.shutdown_kernel(now=True)
except Exception as exc:
    print('R53_ERROR_'+stage+'_'+type(exc).__name__,flush=True)
    raise
print('R54_PASS_'+mode,flush=True)
