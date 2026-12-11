# R27 diagnostics CPU profile; selects by image_catalog at publish time.
compute_node            = "lab-t4-01"
alternate_compute_nodes = ["lab-t4-02"]
workspace_image         = "lab.local/cpu-dev-diag@sha256:9dac23335e7a9af7548a2cb70b8f88d96145dcb372a710a3d20ac0596a764737"
enable_vscode_web       = true
enable_jupyterlab       = false
environment_jupyterlab = {
  "cpu-vscode-web-v4-145-2" = false
  "cpu-dev-diagnostics-r26" = true
}
default_cpu             = "1"
default_memory          = "2"
available_gpu_model     = "none"
available_gpu_count     = 0
gpu_model               = "none"
gpu_pool                = "gpu-standard"
scratch_storage_class   = ""
enable_public_volumes   = false
coder_public_gateway_ip = "192.168.1.205"
