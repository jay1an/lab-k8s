# Separate template/profile: JupyterLab needs its own cached image. A template
# has a single workspace_image, so this cannot be combined with the VS Code Web
# profile above.
compute_node            = "lab-t4-01"
alternate_compute_nodes = ["lab-t4-02"]
workspace_image         = "lab.local/workspace-jupyterlab@sha256:78d108b3bb9449548985778535e7038741af97953f24d8cb0e9c60fe9482d092"
enable_vscode_web       = false
enable_jupyterlab       = true
available_gpu_model     = "Tesla-T4"
available_gpu_count     = 2
gpu_model               = "Tesla-T4"
gpu_pool                = "gpu-standard"
scratch_storage_class   = ""
