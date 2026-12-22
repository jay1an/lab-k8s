# Paste the locals into the template's existing locals blocks (or a new locals block).
# local.effective_image is the selected catalog/workspace image or trusted personal image (full @sha256 reference).
locals {
  lab_env_workspace    = data.coder_workspace.current.id
  lab_env_digest_hex   = element(split("@sha256:", local.effective_image), 1)
  lab_env_image_digest = "sha256:${local.lab_env_digest_hex}"
  lab_env_current      = "${local.home_path}/.lab-env/workspaces/${local.lab_env_workspace}/${local.lab_env_digest_hex}/current"
  # Existing image PATH entries are preserved after the workspace environment bin.
  lab_env_path = "${local.lab_env_current}/bin:/tmp/coder-bin:/opt/jupyterlab/bin:/usr/local/bin:/usr/bin:/bin"
}

# Add these env blocks to the workspace container (same block as CODER_WORKSPACE_ID).
env {
  name  = "LAB_ENV_WORKSPACE_ID"
  value = local.lab_env_workspace
}
env {
  name  = "LAB_ENV_IMAGE_DIGEST"
  value = local.lab_env_image_digest
}
env {
  name  = "VIRTUAL_ENV"
  value = local.lab_env_current
}
env {
  name  = "PATH"
  value = local.lab_env_path
}
env {
  name  = "JUPYTER_PATH"
  value = "${local.lab_env_current}/share/jupyter"
}
# Optional credential-free managed package source (W3):
# env { name = "LAB_PYPI_URL"; value = "https://lab-python-index.lab-python-index.svc.cluster.local:8443/simple/" }
# env { name = "PIP_INDEX_URL"; value = "https://lab-python-index.lab-python-index.svc.cluster.local:8443/simple/" }
# env { name = "PIP_CERT"; value = "/etc/lab-python-index/ca.crt" }
