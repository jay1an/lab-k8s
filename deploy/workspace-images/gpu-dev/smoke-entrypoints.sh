#!/bin/sh
# Run entrypoint checks inside the delivered image. No network except loopback.
set -eu
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
IMAGE=${1:-lab.local/gpu-dev:r33h}
TEMPLATE=${2:-$HERE/../../coder-pilot/workspace/scripts/ensure-dev.sh}
[ -f "$TEMPLATE" ] || { echo "missing template input: $TEMPLATE" >&2; exit 2; }
STORE=/home/jay1an/.local/share/containers/storage; RUNROOT=/home/jay1an/.local/share/containers/storage-runroot
b() { buildah --root "$STORE" --runroot "$RUNROOT" "$@"; }
WORK=$(mktemp -d); C=
cleanup(){ [ -n "$C" ] && b rm "$C" >/dev/null 2>&1 || true; b unshare rm -rf -- "$WORK"; }
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
C=$(b from --pull=never "$IMAGE")
passwd_file="$WORK/passwd"; group_file="$WORK/group"
printf 'u31011:x:31011:31011::/home/dev:/bin/bash\nu31012:x:31012:31012::/home/dev:/bin/bash\n' > "$passwd_file"
printf 'u31011:x:31011:\nu31012:x:31012:\n' > "$group_file"
for uid in 31011 31012; do
  home="$WORK/home-$uid"; mkdir -p "$home"; chmod 0777 "$home"
  b run --network none --user "$uid:$uid" -v "$home:/home/dev:rw" -v "$passwd_file:/tmp/nss-passwd:ro" -v "$group_file:/tmp/nss-group:ro" "$C" -- /bin/sh -lc "
    set -eu
    export HOME=/home/dev TMPDIR=/tmp NSS_WRAPPER_PASSWD=/tmp/nss-passwd NSS_WRAPPER_GROUP=/tmp/nss-group LD_PRELOAD=/usr/local/lib/libnss_wrapper.so
    id; getent passwd $uid
    test ! -w / && echo root-dac-readonly-ok
    /usr/bin/python3 -c 'import torch;print(\"default-torch\",torch.__version__,torch.cuda.is_available())'
    /opt/jupyterlab/bin/python -c 'import torch,jupyterlab;print(\"jupyter-python\",torch.__version__,jupyterlab.__version__)'
    printf 'home-write\n' > /home/dev/probe && cat /home/dev/probe
    ls -l /usr/bin/tini /usr/local/lib/libnss_wrapper.so
  "
done
# ensure-dev + real HTTP as uid 31011, same image
home="$WORK/home-31011"
b run --network none --user 31011:31011 -v "$home:/home/dev:rw" -v "$passwd_file:/tmp/nss-passwd:ro" -v "$group_file:/tmp/nss-group:ro" -v "$TEMPLATE:/tmp/ensure-dev.sh:ro" "$C" -- /bin/sh -lc "
  set -eu
  jpid=; cpid=
  cleanup_apps() {
    if [ -n \"\$jpid\" ]; then kill \$jpid 2>/dev/null || true; wait \$jpid 2>/dev/null || true; fi
    if [ -n \"\$cpid\" ]; then kill \$cpid 2>/dev/null || true; wait \$cpid 2>/dev/null || true; fi
  }
  trap cleanup_apps EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  export HOME=/home/dev TMPDIR=/tmp LAB_HOME=/home/dev NSS_WRAPPER_PASSWD=/tmp/nss-passwd NSS_WRAPPER_GROUP=/tmp/nss-group LD_PRELOAD=/usr/local/lib/libnss_wrapper.so
  /bin/sh /tmp/ensure-dev.sh
  test -d /home/dev/dev && test -w /home/dev/dev && echo ensure-dev-ok
  /usr/local/bin/jupyter --no-browser --ip=127.0.0.1 --port=18888 --ServerApp.token= --ServerApp.password= --ServerApp.base_url=/labtest/ >/tmp/jlab.log 2>&1 &
  jpid=\$!
  for i in \$(seq 1 20); do code=\$(curl -s -o /tmp/status.json -w '%{http_code}' http://127.0.0.1:18888/labtest/api/status || true); [ \"\$code\" = 200 ] && break; sleep 1; done
  echo jupyter-status=\$code
  [ \"\$code\" = 200 ]
  lab=\$(curl -s -L -o /tmp/lab.html -w '%{http_code}' http://127.0.0.1:18888/labtest/lab)
  echo jupyter-lab=\$lab
  [ \"\$lab\" = 200 ]
  /opt/code-server/bin/code-server --bind-addr 127.0.0.1:18889 --auth none >/tmp/cs.log 2>&1 &
  cpid=\$!
  sleep 8
  health=\$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:18889/healthz)
  echo code-server-health=\$health
  [ \"\$health\" = 200 ]
  cleanup_apps; jpid=; cpid=
  tail -3 /tmp/jlab.log
"
b rm "$C" >/dev/null; C=
echo "smoke complete"
