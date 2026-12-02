# OBSOLETE: use build.sh for the reproducible assembly (r33h).
# GPU dev recipe (R33). Built from the accepted local CUDA image; no downloads.
# The actual assembled image also received UI tools from cpu-dev:r15k and the
# workspace-observability scripts; see README.md for the exact steps.
FROM lab.local/cuda-dev:r15s
USER root
# CUDA/PyTorch 2.7.1+cu128 is already in /opt/py313; cached cusparselt wheel fixes
# libcusparseLt.so.0 from /opt/wheelhouse.
RUN pip install --no-index --find-links /opt/wheelhouse nvidia-cusparselt-cu12==0.7.1
RUN mkdir -p /opt/lab-tools/workspace-observability
COPY workspace-status.py /opt/lab-tools/workspace-observability/workspace-status.py
COPY workspace-monitor.py /opt/lab-tools/workspace-observability/workspace-monitor.py
RUN chmod 0755 /opt/lab-tools/workspace-observability/*.py && \
    ln -sf /opt/lab-tools/workspace-observability/workspace-status.py /usr/local/bin/workspace-status && \
    ln -sf /opt/lab-tools/workspace-observability/workspace-monitor.py /usr/local/bin/workspace-monitor
ENV PATH=/opt/node/bin:/opt/jupyterlab/bin:/opt/code-server/bin:/opt/py313/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
ENV LD_LIBRARY_PATH=/opt/py313/lib:/opt/py313/lib/python3.13/site-packages/nvidia/cusparselt/lib:/opt/py313/lib/python3.13/site-packages/nvidia/cusparse/lib
USER 1000
