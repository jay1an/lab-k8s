#!/usr/bin/env python3
import json, pathlib, re, subprocess, sys
ROOT=pathlib.Path(__file__).resolve().parents[1]
LIVE=json.load(open(ROOT/"tests/live-active-templates.json"))
def parse_tf(path):
    text=(ROOT/path).read_text()
    # The profiles are simple HCL; use terraform console? Avoid extra deps.
    return text
def main():
    cpu=parse_tf("profiles/r42-cpu.tfvars"); gpu=parse_tf("profiles/r42-gpu-t4.tfvars")
    # Preserve all live business fields except host/CA.
    for key in ("cpu-dev-diagnostics-r26","cpu-vscode-web-v4-145-2"):
        assert key in cpu
    assert re.search(r'^default_environment\s*=\s*"cpu-dev-diagnostics-r26"', cpu, re.M)
    assert '"0a985f29-705f-46bb-bf6d-caf0e8915d62"' in cpu and '"ad3c6499-6743-4726-b209-836922715c87"' in cpu
    assert 'coder_access_host   = "coder.lab.apple1ab.site"' in cpu and 'coder_ca_config_map = ""' in cpu
    assert re.search(r'^default_cpu\s*=\s*"2"', cpu, re.M) and re.search(r'^default_memory\s*=\s*"4"', cpu, re.M)
    assert re.search(r'^available_gpu_count\s*=\s*0', cpu, re.M)
    assert "environment_jupyterlab" in cpu and '"cpu-dev-diagnostics-r26" = true' in cpu and '"cpu-vscode-web-v4-145-2" = false' in cpu
    assert re.search(r'^available_gpu_count\s*=\s*2', gpu, re.M)
    assert re.search(r'^pool_label_key\s*=\s*"lab\.example/pool"', gpu, re.M)
    for key in ("0a985f29-705f-46bb-bf6d-caf0e8915d62","ad3c6499-6743-4726-b209-836922715c87"):
        assert key in gpu
    assert re.search(r'^default_environment\s*=\s*"gpu-t4-pytorch-r33"', gpu, re.M)
    assert 'coder_access_host       = "coder.lab.apple1ab.site"' in gpu and 'coder_ca_config_map     = ""' in gpu
    assert re.search(r'^default_cpu\s*=\s*"1"', gpu, re.M) and re.search(r'^default_memory\s*=\s*"2"', gpu, re.M)
    assert 'lab-coder-ca' not in cpu and 'lab-coder-ca' not in gpu
    print("live parity OK: CPU env/catalog/claims/2x4, GPU 0/1/2/claims, new host/CA only")
if __name__=="__main__": main()
