#!/bin/sh
# Rebuild gpu-dev from the two cached accepted images. Run as the build user, no network.
set -eu
BASE_CPU=lab.local/cpu-dev:r15k
BASE_CUDA=lab.local/cuda-dev:r15s
OUT=${1:-lab.local/gpu-dev:r33f}
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
# UI/tool tree from the Debian CPU image (code-server, jupyterlab, node, lab-tools).
c2=$(buildah from "$BASE_CPU")
buildah run "$c2" -- tar -C /opt -cf - code-server jupyterlab node lab-tools > "$WORK/ui.tar"
buildah run "$c2" -- tar -C /usr/local/bin -cf - jupyter > "$WORK/jupyter.tar"
buildah rm "$c2" >/dev/null
# CUDA Python and runtime from the CUDA image.
c3=$(buildah from "$BASE_CUDA")
buildah run "$c3" -- tar -C /opt -cf - python py313 wheelhouse > "$WORK/cuda-opt.tar"
buildah run "$c3" -- tar -C /usr/local -cf - cuda-12.8 > "$WORK/cuda-libs.tar"
buildah run "$c3" -- tar -C /usr/lib/x86_64-linux-gnu -cf - libnccl.so.2 libnccl.so.2.25.1 > "$WORK/nccl.tar"
buildah rm "$c3" >/dev/null
c=$(buildah from "$BASE_CPU")
buildah config --user 0 "$c"
buildah run "$c" -- rm -rf /opt/py313 /opt/python
buildah add "$c" "$WORK/ui.tar" /opt
buildah add "$c" "$WORK/jupyter.tar" /usr/local/bin
buildah add "$c" "$WORK/cuda-opt.tar" /opt
buildah add "$c" "$WORK/cuda-libs.tar" /usr/local
buildah add "$c" "$WORK/nccl.tar" /usr/lib/x86_64-linux-gnu
buildah run "$c" -- /bin/sh -c "echo /opt/py313/lib/python3.13/site-packages > /opt/jupyterlab/lib/python3.13/site-packages/zz-torch-cuda.pth; echo /opt/py313/lib/python3.13/site-packages > /usr/local/lib/python3.13/dist-packages/zz-torch-cuda.pth"
buildah run "$c" -- /bin/sh -c 'ln -sf /usr/local/cuda-12.8 /usr/local/cuda'
buildah run "$c" -- /bin/sh -lc '/opt/py313/bin/python3 -m pip install --no-index --find-links /opt/wheelhouse nvidia-cusparselt-cu12==0.7.1'
buildah copy "$c" "$(dirname "$0")/workspace-status.py" /opt/lab-tools/workspace-observability/workspace-status.py
buildah copy "$c" "$(dirname "$0")/workspace-monitor.py" /opt/lab-tools/workspace-observability/workspace-monitor.py
buildah run "$c" -- /bin/sh -c 'chmod 0755 /opt/lab-tools/workspace-observability/*.py; ln -sf /opt/lab-tools/workspace-observability/workspace-status.py /usr/local/bin/workspace-status; ln -sf /opt/lab-tools/workspace-observability/workspace-monitor.py /usr/local/bin/workspace-monitor'
buildah config --env PATH=/opt/py313/bin:/usr/local/cuda/bin:/opt/jupyterlab/bin:/opt/node/bin:/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin \
  --env LD_LIBRARY_PATH=/opt/py313/lib:/opt/py313/lib/python3.13/site-packages/nvidia/cudnn/lib:/opt/py313/lib/python3.13/site-packages/nvidia/cusparselt/lib:/usr/local/cuda/lib64 \
  --user 1000 "$c"
buildah commit "$c" "$OUT"
buildah rm "$c" >/dev/null
echo "built $OUT"
