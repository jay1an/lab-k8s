#!/bin/sh
# Reproducible gpu-dev assembly from cached images. No network, no pull.
set -eu
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
STORE=/home/jay1an/.local/share/containers/storage
RUNROOT=/home/jay1an/.local/share/containers/storage-runroot
OUT=${1:-lab.local/gpu-dev:r33h}
STATUS="$HERE/../../workspace-observability-r31/workspace-status.py"
MONITOR="$HERE/../../workspace-observability-r31/workspace-monitor.py"
for input in "$STATUS" "$MONITOR"; do
  [ -f "$input" ] || { echo "missing input: $input" >&2; exit 2; }
done
b() { buildah --root "$STORE" --runroot "$RUNROOT" "$@"; }
WORK=$(mktemp -d); C=; C2=; C3=
cleanup() { [ -n "$C" ] && b rm "$C" >/dev/null 2>&1 || true; [ -n "$C2" ] && b rm "$C2" >/dev/null 2>&1 || true; [ -n "$C3" ] && b rm "$C3" >/dev/null 2>&1 || true; rm -rf "$WORK"; }
trap cleanup EXIT INT TERM
b info >/dev/null 2>&1 || { echo "buildah store unavailable: $STORE" >&2; exit 2; }
C2=$(b from --pull=never lab.local/cpu-dev:r15k)
b run "$C2" -- tar -C /opt -cf - code-server jupyterlab node lab-tools > "$WORK/ui.tar"
b run "$C2" -- tar -C /usr/local/bin -cf - jupyter > "$WORK/jupyter.tar"
b rm "$C2" >/dev/null; C2=
C3=$(b from --pull=never lab.local/cuda-dev:r15s)
b run "$C3" -- tar -C /opt -cf - python py313 wheelhouse > "$WORK/cuda-opt.tar"
b run "$C3" -- tar -C /usr/local -cf - cuda-12.8 > "$WORK/cuda-libs.tar"
b run "$C3" -- tar -C /usr/lib/x86_64-linux-gnu -cf - libnccl.so.2 libnccl.so.2.25.1 > "$WORK/nccl.tar"
b rm "$C3" >/dev/null; C3=
C=$(b from --pull=never lab.local/cpu-dev:r15k)
b config --user 0 "$C"
b run "$C" -- rm -rf /opt/py313 /opt/python
b add "$C" "$WORK/ui.tar" /opt
b add "$C" "$WORK/jupyter.tar" /usr/local/bin
b add "$C" "$WORK/cuda-opt.tar" /opt
b add "$C" "$WORK/cuda-libs.tar" /usr/local
b add "$C" "$WORK/nccl.tar" /usr/lib/x86_64-linux-gnu
b run "$C" -- /bin/sh -c 'ln -sfn /usr/local/cuda-12.8 /usr/local/cuda; echo /opt/py313/lib/python3.13/site-packages > /opt/jupyterlab/lib/python3.13/site-packages/zz-torch-cuda.pth; echo /opt/py313/lib/python3.13/site-packages > /usr/local/lib/python3.13/dist-packages/zz-torch-cuda.pth'
b run "$C" -- /bin/sh -lc '/opt/py313/bin/python3 -m pip install --no-index --find-links /opt/wheelhouse nvidia-cusparselt-cu12==0.7.1'
b copy "$C" "$STATUS" /opt/lab-tools/workspace-observability/workspace-status.py
b copy "$C" "$MONITOR" /opt/lab-tools/workspace-observability/workspace-monitor.py
b run "$C" -- /bin/sh -c 'chmod 0755 /opt/lab-tools/workspace-observability/*.py; ln -sf /opt/lab-tools/workspace-observability/workspace-status.py /usr/local/bin/workspace-status; ln -sf /opt/lab-tools/workspace-observability/workspace-monitor.py /usr/local/bin/workspace-monitor'
b config --env PATH=/opt/jupyterlab/bin:/opt/py313/bin:/usr/local/cuda/bin:/opt/node/bin:/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin \
  --env LD_LIBRARY_PATH=/opt/py313/lib:/opt/py313/lib/python3.13/site-packages/nvidia/cudnn/lib:/opt/py313/lib/python3.13/site-packages/nvidia/cusparselt/lib:/usr/local/cuda/lib64:/usr/lib/x86_64-linux-gnu \
  --user 1000 "$C"
b commit "$C" "$OUT"
b rm "$C" >/dev/null; C=
echo "built $OUT"
