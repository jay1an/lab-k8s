# GPU dev build (R33F)

`build.sh` is the reproducible assembly: cached `cpu-dev:r15k` supplies the Debian UI/Jupyter/
tini/nss_wrapper tree; cached `cuda-dev:r15s` supplies `/opt/python`, `/opt/py313` and
`/usr/local/cuda-12.8`. It fails closed if a cached image or input is absent; no network.

```sh
./build.sh lab.local/gpu-dev:r33f
```

Inputs (for W3): `build.sh`, `workspace-status.py`, `workspace-monitor.py`.
Expected interfaces: `/usr/bin/tini`, `/bin/sh`, `/bin/bash`,
`/usr/local/lib/libnss_wrapper.so`, Jupyter launcher `/usr/local/bin/jupyter`
(execs `/opt/jupyterlab/bin/python -m jupyterlab`), `code-server`, `workspace-status`,
`workspace-monitor`, `/opt/py313/bin/python3`, `/usr/local/cuda/lib64`.

The final r33f smoke showed Jupyter 4.6.6 and tini/nss_wrapper present, but `torch` was missing
in that assembled image; see `docs/reports/W1-R33F.md`. Do not register until a torch import
and real Jupyter HTTP check pass in one image.
