#!/bin/sh
# Invoked by smoke-entrypoints.sh inside its network-isolated temporary container.
set -eu
export HOME=/home/dev LAB_HOME=/home/dev TMPDIR=/tmp
export NSS_WRAPPER_PASSWD=/tmp/nss-passwd NSS_WRAPPER_GROUP=/tmp/nss-group
export LD_PRELOAD=/usr/local/lib/libnss_wrapper.so

uid=$(id -u)
[ "$uid" = "$1" ]
getent passwd "$uid"
test ! -w /
printf 'home-write\n' > "$HOME/probe"
test -x /usr/bin/tini
/usr/bin/python3 -c 'import torch; print("default-torch", torch.__version__, torch.cuda.is_available())'
/opt/jupyterlab/bin/python -c 'import torch, jupyterlab; print("jupyter-python", torch.__version__, jupyterlab.__version__)'
/bin/sh /tmp/ensure-dev.sh
test -d "$HOME/dev"
test -w "$HOME/dev"
echo "user $uid ensure-dev-ok"

jpid=
cpid=
cleanup_apps() {
  for pid in "$jpid" "$cpid"; do
    [ -n "$pid" ] || continue
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
  done
}
trap cleanup_apps EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

wait_http() {
  for i in $(seq 1 20); do
    kill -0 "$1" 2>/dev/null || break
    code=$(curl --max-time 3 -s -L -o /dev/null -w '%{http_code}' "$3" || true)
    if [ "$code" = 200 ]; then
      echo "$2=200"
      return 0
    fi
    sleep 1
  done
  echo "$2 failed for user $uid" >&2
  return 1
}

/usr/local/bin/jupyter --no-browser --ip=127.0.0.1 --port=18888 \
  --ServerApp.token= --ServerApp.password= --ServerApp.base_url=/labtest/ >"$HOME/jlab.log" 2>&1 &
jpid=$!
wait_http "$jpid" jupyter-status http://127.0.0.1:18888/labtest/api/status
wait_http "$jpid" jupyter-lab http://127.0.0.1:18888/labtest/lab
/opt/code-server/bin/code-server --bind-addr 127.0.0.1:18889 --auth none >"$HOME/cs.log" 2>&1 &
cpid=$!
wait_http "$cpid" code-server-health http://127.0.0.1:18889/healthz
