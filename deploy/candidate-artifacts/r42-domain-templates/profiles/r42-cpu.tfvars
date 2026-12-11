# CPU-only profile: no GPU model, no GPU options, 2 vCPU / 4 GiB default.
# The template still supports GPU profiles; this one must not offer them.
compute_node            = "lab-t4-01"
alternate_compute_nodes = ["lab-t4-02"]
workspace_image         = "lab.local/workspace-cpu-vscode-web@sha256:8b4e536d0bf65ee5b567ea839a399e6426d71c6ba7483d5f9327fc740fe04bab"
image_catalog = {
  "cpu-vscode-web-v4-145-2" = "lab.local/workspace-cpu-vscode-web@sha256:8b4e536d0bf65ee5b567ea839a399e6426d71c6ba7483d5f9327fc740fe04bab"
  "cpu-dev-diagnostics-r26" = "lab.local/cpu-dev-diag@sha256:9dac23335e7a9af7548a2cb70b8f88d96145dcb372a710a3d20ac0596a764737"
}
default_environment = "cpu-dev-diagnostics-r26"
environment_jupyterlab = {
  "cpu-dev-diagnostics-r26" = true
  "cpu-vscode-web-v4-145-2" = false
}
enable_vscode_web     = true
enable_jupyterlab     = false
default_cpu           = "2"
default_memory        = "4"
available_gpu_model   = "none"
available_gpu_count   = 0
gpu_model             = "none"
gpu_pool              = "gpu-standard"
scratch_storage_class = ""
enable_public_volumes = false
public_volume_claims = {
  "0a985f29-705f-46bb-bf6d-caf0e8915d62" = ["models", "datasets"]
  "ad3c6499-6743-4726-b209-836922715c87" = ["models", "datasets"]
}
coder_public_gateway_ip = "192.168.1.205"

# R42 public domain migration: system CA only, no legacy private CA.
coder_access_host   = "coder.lab.apple1ab.site"
coder_ca_config_map = ""
