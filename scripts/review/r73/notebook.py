import os
import subprocess
import tempfile

with tempfile.TemporaryDirectory(dir="/tmp") as runtime:
    env = dict(os.environ, IPYTHONDIR=runtime, JUPYTER_RUNTIME_DIR=runtime, PYTHONDONTWRITEBYTECODE="1")
    subprocess.run(["/opt/jupyterlab/bin/python", "-IB", "-c", KERNEL_CHECK],
                   cwd=runtime, env=env, timeout=50, check=True)
