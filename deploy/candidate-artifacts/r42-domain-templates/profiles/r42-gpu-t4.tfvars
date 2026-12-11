# R42 T4 profile: actual cached GPU image and new public host.
compute_node            = "lab-t4-01"
alternate_compute_nodes = ["lab-t4-02"]
workspace_image         = "lab.local/gpu-dev@sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed"
image_catalog = {
  "gpu-t4-pytorch-r33" = "lab.local/gpu-dev@sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed"
}
default_environment = "gpu-t4-pytorch-r33"
enable_vscode_web   = true
enable_jupyterlab   = true
environment_jupyterlab = {
  "gpu-t4-pytorch-r33" = true
}
default_cpu           = "1"
default_memory        = "2"
available_gpu_model   = "Tesla-T4"
available_gpu_count   = 2
gpu_model             = "Tesla-T4"
gpu_pool              = "gpu-standard"
pool_label_key        = "lab.example/pool"
scratch_storage_class = ""
enable_public_volumes = false
public_volume_claims = {
  "0a985f29-705f-46bb-bf6d-caf0e8915d62" = ["models", "datasets"]
  "ad3c6499-6743-4726-b209-836922715c87" = ["models", "datasets"]
}
coder_public_gateway_ip = "192.168.1.205"
coder_access_host       = "coder.lab.apple1ab.site"
coder_ca_config_map     = ""
