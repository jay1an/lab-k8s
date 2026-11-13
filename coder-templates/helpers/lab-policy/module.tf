# Controlled template helper: reserve capacity before any resource is created.
#
# The helper binary and the provisioner token come from the admin-controlled
# template image and a Secret mounted into the provisioner. They must never be
# template parameters, workspace environment variables or Terraform outputs.
#
# Coder injects CODER_WORKSPACE_ID and CODER_WORKSPACE_BUILD_ID into the
# Terraform process, so the helper cannot be tricked into using another build.

variable "lab_policy_internal_url" {
  type        = string
  description = "Internal Lab API base URL, reachable only from the provisioner."
}

variable "lab_policy_provisioner_token" {
  type        = string
  sensitive   = true
  description = "Provisioner-role service token. Never expose it to users."
}

data "external" "lab_policy_admit" {
  program = ["lab-policy-helper"]

  query = {
    owner_id            = data.coder_workspace_owner.current.id
    template_id         = data.coder_workspace.current.template_id
    template_version_id = data.coder_workspace.current.template_version_id
    workspace_name      = data.coder_workspace.current.name
    transition          = data.coder_workspace.current.transition
  }

  # The helper reads the URL, token, workspace id and build id from the
  # provisioner environment; only non-secret inputs are passed here.
}

# Fail the apply when admission did not allow the build. The helper already
# exits non-zero; this makes the dependency explicit for plan output.
resource "terraform_data" "lab_policy_gate" {
  input = data.external.lab_policy_admit.result

  lifecycle {
    precondition {
      condition     = data.external.lab_policy_admit.result.allow == "true"
      error_message = "Lab policy did not admit this workspace build."
    }
  }
}
