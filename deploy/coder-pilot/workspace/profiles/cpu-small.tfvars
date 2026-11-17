# Minimal CPU profile: the verified VS Code Web image (cached on both compute
# nodes). This image is NOT the CUDA base; it is the only image here that ships
# code-server, so the CPU pilot uses it for terminal + browser IDE.
compute_node            = "lab-t4-01"
alternate_compute_nodes = ["lab-t4-02"]
workspace_image         = "lab.local/workspace-cpu-vscode-web@sha256:8b4e536d0bf65ee5b567ea839a399e6426d71c6ba7483d5f9327fc740fe04bab"
enable_vscode_web       = true
enable_jupyterlab       = false
available_gpu_model     = "Tesla-T4"
available_gpu_count     = 2
gpu_model               = "Tesla-T4"
gpu_pool                = "gpu-standard"
scratch_storage_class   = ""
