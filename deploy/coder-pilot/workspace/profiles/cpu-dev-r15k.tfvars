# New tool image from W1's r15k ref (cpu-dev). Not published until the image is
# imported; it coexists with the old CPU template version, which keeps using the
# already cached workspace-cpu-vscode-web image.
compute_node            = "lab-t4-01"
alternate_compute_nodes = ["lab-t4-02"]
workspace_image         = "lab.local/cpu-dev@sha256:2bfaec204cfe83e0b8bf8bdb451a0ebbb8660c93221189bc4535d3959421db76"
enable_vscode_web       = false
enable_jupyterlab       = false
jupyter_subdomain       = false
default_cpu             = "2"
default_memory          = "4"
available_gpu_model     = "none"
available_gpu_count     = 0
gpu_model               = "none"
gpu_pool                = "gpu-standard"
scratch_storage_class   = ""
enable_public_volumes   = false
