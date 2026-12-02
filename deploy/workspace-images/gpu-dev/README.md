# GPU dev candidate (R33)

- Image: `lab.local/gpu-dev:r33`
- ID: `sha256:2718f50e26bc...` (buildah image id at export time)
- OCI: `/home/jay1an/coder/target-r33/gpu-dev.oci.tar` (13G)
- Base: accepted `lab.local/cuda-dev:r15s` (PyTorch 2.7.1+cu128, CUDA 12.8, Python 3.13)
- UI tools copied from `cpu-dev:r15k`: `/opt/code-server`, `/opt/jupyterlab`, `/opt/node`,
  `/opt/lab-tools`; `workspace-status`/`workspace-monitor` installed under `/opt/lab-tools`.
- Cached `nvidia-cusparselt-cu12==0.7.1` installed from `/opt/wheelhouse` (fixes
  `libcusparseLt.so.0`); no new download.

## Smoke (UID 31011/31012, no GPU)

```text
torch 2.7.1+cu128, CUDA 12.8, cuda.is_available()=False  (no GPU on build host)
code-server works
workspace-status JSON works
jupyter: currently fails: /usr/local/bin/jupyter execs /opt/jupyterlab/bin/python,
which is missing in this image. Needs a short follow-up (point to /opt/py313/bin/python3
and ensure jupyterlab packages are present) before W3 registers Jupyter.
```

No nvidia-smi/GPU is available on the build host, so `gpu-dev` is **not** a verified GPU
workspace; T4 allocation/real tensor test remains a joint field step. A real smoke must run
`torch.cuda.is_available()`, device count/model, and a small tensor add + synchronize on the
allocated T4.
