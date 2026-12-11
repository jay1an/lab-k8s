# CPU-only profile: no GPU model, no GPU options, 2 vCPU / 4 GiB default.
# The template still supports GPU profiles; this one must not offer them.
compute_node            = "lab-t4-01"
alternate_compute_nodes = ["lab-t4-02"]
workspace_image         = "lab.local/workspace-cpu-vscode-web@sha256:8b4e536d0bf65ee5b567ea839a399e6426d71c6ba7483d5f9327fc740fe04bab"
enable_vscode_web       = true
enable_jupyterlab       = false
default_cpu             = "2"
default_memory          = "4"
available_gpu_model     = "none"
available_gpu_count     = 0
gpu_model               = "none"
gpu_pool                = "gpu-standard"
scratch_storage_class   = ""
enable_public_volumes   = false
coder_public_gateway_ip = "192.168.1.205"

# R42 public domain migration: system CA only, no legacy private CA.
coder_access_host   = "coder.lab.apple1ab.site"
coder_ca_config_map = ""
