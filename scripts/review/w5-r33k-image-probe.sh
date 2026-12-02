#!/bin/sh
set +e
echo "UID=$(id -u) GID=$(id -g) USER=${USER:-} HOME=$HOME"
echo "TINI=$([ -x /usr/bin/tini ] && echo yes || echo no)"; /usr/bin/tini -- /bin/echo TINI_EXEC_OK 2>&1; echo "TINI_RC=$?"
echo "NSS=$(ls /usr/local/lib/libnss_wrapper.so 2>/dev/null || echo missing)"
mkdir -p /home/qa/.runtime
uid=$(id -u); gid=$(id -g); user=${USER:-dev}
printf '%s:x:%s:%s:%s:/home/qa:/bin/sh\nnobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin\n' "$user" "$uid" "$gid" "$user" >/home/qa/.runtime/passwd
printf '%s:x:%s:\nnogroup:x:65534:\n' "$user" "$gid" >/home/qa/.runtime/group
export LD_PRELOAD=/usr/local/lib/libnss_wrapper.so NSS_WRAPPER_PASSWD=/home/qa/.runtime/passwd NSS_WRAPPER_GROUP=/home/qa/.runtime/group
getent passwd "$user"; echo "GETENT_USER=$?"
getent passwd "$(id -u)"; echo "GETENT_UID=$?"
printf 'home-marker\n' > /home/qa/home-marker; echo "HOME_WRITE_RC=$?"
echo "ROOT_MOUNT=$(grep ' / ' /proc/mounts | head -1)"; if (: > /usr/local/bin/w5-probe) 2>/dev/null; then echo ROOT_WRITE_UNEXPECTED; else echo ROOT_READONLY_OK; fi
if (: > /tmp/w5-probe) 2>/dev/null; then echo TMP_WRITE_OK; else echo TMP_WRITE_FAILED; fi
python3 -c 'import sys,torch,jupyterlab; print("TORCH",torch.__version__,"CUDA",torch.version.cuda,"AVAIL",torch.cuda.is_available(),"PY",sys.executable,"JLAB",jupyterlab.__version__)' 2>&1; echo "TORCH_RC=$?"
/opt/jupyterlab/bin/python3 -c 'import torch; print("NOTEBOOK_PY_TORCH", torch.__version__)' 2>&1; echo "NOTEBOOK_TORCH_RC=$?"
python3 -m jupyterlab --no-browser --ip=127.0.0.1 --port=18888 --ServerApp.token='' --ServerApp.password='' --ServerApp.root_dir=/home/qa >/home/qa/jupyter.log 2>&1 & JP=$!
code-server --bind-addr 127.0.0.1:18889 --auth none --user-data-dir /home/qa/.code-server --extensions-dir /home/qa/.code-server/extensions >/home/qa/code.log 2>&1 & CP=$!
okj=0; okc=0
for i in $(seq 1 40); do
  [ "$okj" = 0 ] && curl -fsS -o /dev/null http://127.0.0.1:18888/lab 2>/dev/null && { okj=1; echo JUPYTER_HTTP_OK; }
  [ "$okc" = 0 ] && curl -fsS -o /dev/null http://127.0.0.1:18889/ 2>/dev/null && { okc=1; echo CODESERVER_HTTP_OK; }
  [ "$okj" = 1 ] && [ "$okc" = 1 ] && break
  sleep 1
done
[ "$okj" = 1 ] || { echo JUPYTER_HTTP_FAILED; tail -30 /home/qa/jupyter.log; }
[ "$okc" = 1 ] || { echo CODESERVER_HTTP_FAILED; tail -20 /home/qa/code.log; }
kill $JP $CP 2>/dev/null; wait $JP 2>/dev/null; wait $CP 2>/dev/null
echo DONE
