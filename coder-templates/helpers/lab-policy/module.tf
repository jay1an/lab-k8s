# Controlled template helper: persist the reservation and trusted binding
# before any managed workload is created.
#
# Coder 2.38.7 does not expose coder_workspace.template_version_id; the helper
# asks the Lab API, which reads the real version from the official build API.
# All values returned to Terraform are strings, as external data sources require.

terraform {
  required_providers {
    external = {
      source  = "hashicorp/external"
      version = "2.3.4"
    }
  }
}

# The URL and token are injected into the provisioner environment by the
# deployment (Secret/env), never as template parameters or outputs.
variable "lab_policy_internal_url" {
  type        = string
  sensitive   = false
  description = "Internal Lab API base URL, reachable only from the provisioner."
}

variable "lab_policy_provisioner_token" {
  type        = string
  sensitive   = true
  description = "Provisioner-role service token; injected from a Secret, never a parameter."
}

# Stop and delete must not depend on the policy service: they only release
# capacity, which the runtime does from observations.
locals {
  lab_policy_gate_enabled = contains(["start", "create", "update", "restart"],
  [data.coder_workspace.current.transition])
}

data "external" "lab_policy_admit" {
  count = local.lab_policy_gate_enabled ? 1 : 0
  program = ["lab-policy-helper"]

  query = {
    owner_id            = data.coder_workspace_owner.current.id
    template_id         = data.coder_workspace.current.template_id
    workspace_name      = data.coder_workspace.current.name
    transition          = data.coder_workspace.current.transition
  }
}

resource "terraform_data" "lab_policy_gate" {
  count = local.lab_policy_gate_enabled ? 1 : 0
  input = data.external.lab_policy_admit[0].result

  lifecycle {
    precondition {
      condition     = data.external.lab_policy_admit[0].result.allow == "true"
      error_message = "Lab policy did not admit this workspace build."
    }
  }
}

# Every managed workload must depend on the gate so it cannot start first:
#
#   depends_on = [terraform_data.lab_policy_gate]
