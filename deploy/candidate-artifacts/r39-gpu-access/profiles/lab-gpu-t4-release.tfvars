# Formal lab-gpu-t4 release profile: all Policy-approved members; 0/1/2 cards.
# R39 standard GPU profile: two T4 cards per node, grant decides 1/2 cards.
# R33 single-T4 pilot profile. NOT DEPLOYABLE until the W1 GPU image digest
# and the server-side GPU grant for the validated pilot owner are supplied.
# Keep CPU template 68050cc3 and its active version unchanged.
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
gpu_runtime_class     = "lab-nvidia-workspace"
scratch_storage_class = ""
enable_public_volumes = false
# Server-approved owner -> read-only public claims; fill from W2, empty means
# no public mounts.
public_volume_claims    = {}
approved_gpu_type_ids   = ["tesla-t4-16gb"]
environment_gpu_models  = { "gpu-t4-pytorch-r33" = ["tesla-t4-16gb"] }
pilot_owner_ids         = []
coder_public_gateway_ip = "192.168.1.205"

pilot_owner_only = false
