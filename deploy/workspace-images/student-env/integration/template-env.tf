# Template-side fragment: put these in the workspace container env so the Coder agent,
# Jupyter process and code-server all start with the same persistent environment. This is
# distinct from the startup script (a child process cannot export to the agent after it starts).
#
# locals {
#   lab_env_workspace = data.coder_workspace.current.id
#   lab_env_digest    = replace(var.workspace_image, "sha256:", "")
#   lab_env_current   = "${local.home_path}/.lab-env/workspaces/${local.lab_env_workspace}/${local.lab_env_digest}/current"
# }
env { name = "LAB_ENV_WORKSPACE_ID" value = data.coder_workspace.current.id }
env { name = "LAB_ENV_IMAGE_DIGEST" value = var.workspace_image }
env { name = "VIRTUAL_ENV"; value = local.lab_env_current }
# lab_container_path is the existing container PATH from the template, preserved as a suffix.
env { name = "PATH"; value = "${local.lab_env_current}/bin:/tmp/coder-bin:/opt/jupyterlab/bin:${local.lab_container_path}" }
env { name = "JUPYTER_PATH"; value = "${local.lab_env_current}/share/jupyter" }
# Optional, credential-free:
# env { name = "PIP_INDEX_URL"; value = "https://lab-python-index.lab-python-index.svc.cluster.local:8443/simple/" }
# env { name = "PIP_CERT"; value = "/etc/lab-python-index/ca.crt" }
