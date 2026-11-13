# Minimal but realistic controlled template used only to validate the helper
# wiring with the pinned providers. It is not deployed.

terraform {
  required_providers {
    coder = {
      source  = "coder/coder"
      version = "2.20.0"
    }
    external = {
      source  = "hashicorp/external"
      version = "2.3.4"
    }
  }
}

provider "coder" {}

data "coder_workspace" "current" {}
data "coder_workspace_owner" "current" {}

variable "lab_policy_internal_url" {
  type    = string
  default = "http://127.0.0.1:8100"
}

variable "lab_policy_provisioner_token" {
  type      = string
  default   = ""
  sensitive = true
}

locals {
  lab_policy_gate_enabled = contains(["start", "create", "update", "restart"],
  [data.coder_workspace.current.transition])
}

data "external" "lab_policy_admit" {
  count   = local.lab_policy_gate_enabled ? 1 : 0
  program = ["lab-policy-helper"]

  query = {
    owner_id       = data.coder_workspace_owner.current.id
    template_id    = data.coder_workspace.current.template_id
    workspace_name = data.coder_workspace.current.name
    transition     = data.coder_workspace.current.transition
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

# A stand-in workload: everything managed must depend on the gate.
resource "terraform_data" "workspace" {
  count = local.lab_policy_gate_enabled ? 1 : 0
  input = data.coder_workspace.current.id

  depends_on = [terraform_data.lab_policy_gate]
}
