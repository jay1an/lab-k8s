# The CPU base already contains code-server, Node, the CLI tools and Jupyter.
# Retain these layers in place. Only the CUDA runtime tree comes from the second image.
FROM lab.local/cuda-dev:r15s AS toolkit
FROM lab.local/cpu-dev:r15k
USER root
COPY --from=toolkit /opt/python/ /opt/python/
COPY --from=toolkit /opt/py313/ /opt/py313/
COPY --from=toolkit /opt/wheelhouse/ /opt/wheelhouse/
COPY --from=toolkit /usr/local/cuda-12.8/ /usr/local/cuda-12.8/
COPY --from=toolkit /usr/lib/x86_64-linux-gnu/libnccl.so.2.25.1 /usr/lib/x86_64-linux-gnu/
RUN set -eu; \
    ln -sfn libnccl.so.2.25.1 /usr/lib/x86_64-linux-gnu/libnccl.so.2; \
    ln -sfn /usr/local/cuda-12.8 /usr/local/cuda; \
    for packages in /opt/jupyterlab/lib/python3.13/site-packages /usr/local/lib/python3.13/dist-packages; do \
        echo /opt/py313/lib/python3.13/site-packages > "$packages/zz-torch-cuda.pth"; \
    done; \
    /opt/py313/bin/python3 -m pip install --no-cache-dir --no-index --find-links /opt/wheelhouse nvidia-cusparselt-cu12==0.7.1

COPY workspace-status.py workspace-monitor.py /opt/lab-tools/workspace-observability/
RUN set -eu; \
    for tool in workspace-status workspace-monitor; do \
        path="/opt/lab-tools/workspace-observability/$tool.py"; \
        chmod 0755 "$path"; \
        ln -sf "$path" "/usr/local/bin/$tool"; \
    done
ENV PATH=/opt/jupyterlab/bin:/opt/py313/bin:/usr/local/cuda/bin:/opt/node/bin:/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin \
    LD_LIBRARY_PATH=/opt/py313/lib:/opt/py313/lib/python3.13/site-packages/nvidia/cudnn/lib:/opt/py313/lib/python3.13/site-packages/nvidia/cusparselt/lib:/usr/local/cuda/lib64:/usr/lib/x86_64-linux-gnu
USER 1000
