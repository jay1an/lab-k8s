# CPU-only JupyterLab candidate: cached JupyterLab image, zero GPU options,
# same Home/NSS/workspace id/CA/gate. Never offers a GPU.
compute_node            = "lab-t4-01"
alternate_compute_nodes = ["lab-t4-02"]
workspace_image         = "lab.local/workspace-jupyterlab@sha256:78d108b3bb9449548985778535e7038741af97953f24d8cb0e9c60fe9482d092"
enable_vscode_web       = false
enable_jupyterlab       = true
jupyter_subdomain       = false
default_cpu             = "2"
default_memory          = "4"
available_gpu_model     = "none"
available_gpu_count     = 0
gpu_model               = "none"
gpu_pool                = "gpu-standard"
scratch_storage_class   = ""
enable_public_volumes   = false
