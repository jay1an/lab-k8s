mock_provider "coder" {
  mock_data "coder_workspace" {
    defaults = {
      id = "99999999-9999-4999-8999-999999999999", name = "review",
      template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", transition = "start", start_count = 1
    }
  }
  mock_data "coder_workspace_owner" {
    defaults = { id = "0a985f29-705f-46bb-bf6d-caf0e8915d62", name = "r22a", login_type = "password" }
  }
}
mock_provider "kubernetes" {}
mock_provider "external" {}

variables {
  compute_node            = "lab-t4-01"
  alternate_compute_nodes = ["lab-t4-02"]
  workspace_image         = "lab.local/gpu-dev@sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed"
  image_catalog           = { "gpu-t4-pytorch-r33" = "lab.local/gpu-dev@sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed" }
  default_environment     = "gpu-t4-pytorch-r33"
  enable_vscode_web       = true
  enable_jupyterlab       = true
  environment_jupyterlab  = { "gpu-t4-pytorch-r33" = true }
  default_cpu             = "1"
  default_memory          = "2"
  available_gpu_model     = "Tesla-T4"
  available_gpu_count     = 1
  gpu_model               = "Tesla-T4"
  gpu_pool                = "gpu-standard"
  scratch_storage_class   = ""
  coder_public_gateway_ip = "192.168.1.205"
  public_volume_claims    = { "0a985f29-705f-46bb-bf6d-caf0e8915d62" = ["models", "datasets"] }
  pilot_owner_ids         = ["0a985f29-705f-46bb-bf6d-caf0e8915d62"]
  lab_policy_helper       = "tests/fixtures/pilot-admit.sh"
}

run "template_import_skips_guard" {
  command = plan
  override_data {
    target = data.coder_parameter.environment[0]
    values = { value = "gpu-t4-pytorch-r33" }
  }
  override_data {
    target = data.coder_parameter.cpu
    values = { value = "1" }
  }
  override_data {
    target = data.coder_parameter.memory
    values = { value = "2" }
  }
  override_data {
    target = data.coder_parameter.host
    values = { value = "auto" }
  }
  override_data {
    target = data.coder_parameter.gpu_count
    values = { value = "1" }
  }
  override_data {
    target = data.external.build_context
    values = { result = { build_id = "" } }
  }
}

run "pilot_owner_allowed" {
  command = plan
  override_data {
    target = data.coder_parameter.environment[0]
    values = { value = "gpu-t4-pytorch-r33" }
  }
  override_data {
    target = data.coder_parameter.cpu
    values = { value = "1" }
  }
  override_data {
    target = data.coder_parameter.memory
    values = { value = "2" }
  }
  override_data {
    target = data.coder_parameter.host
    values = { value = "auto" }
  }
  override_data {
    target = data.coder_parameter.gpu_count
    values = { value = "1" }
  }
  override_data {
    target = data.external.build_context
    values = { result = { build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" } }
  }
  assert {
    condition = length(coder_app.jupyterlab) == 1 && length(coder_app.vscode_web) == 1
    error_message = "GPU pilot must keep JupyterLab and VS Code apps"
  }
  assert {
    condition = length([for m in coder_agent.workspace.metadata : m if m.key == "workspace_runtime_v1"]) == 1
    error_message = "GPU pilot must keep the runtime monitor metadata"
  }
  assert {
    condition = (
      length([for v in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].volume : v if contains(["models","datasets"], v.name)]) == 2 &&
      length([for m in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].volume_mount : m if contains(["/models","/datasets"], m.mount_path) && m.read_only]) == 2
    )
    error_message = "GPU pilot must keep models/datasets read-only mounts"
  }

}

run "other_owner_rejected_before_gate" {
  command = plan
  override_data {
    target = data.coder_parameter.environment[0]
    values = { value = "gpu-t4-pytorch-r33" }
  }
  override_data {
    target = data.coder_parameter.cpu
    values = { value = "1" }
  }
  override_data {
    target = data.coder_parameter.memory
    values = { value = "2" }
  }
  override_data {
    target = data.coder_parameter.host
    values = { value = "auto" }
  }
  override_data {
    target = data.coder_parameter.gpu_count
    values = { value = "1" }
  }
  override_data {
    target = data.external.build_context
    values = { result = { build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" } }
  }
  override_data {
    target = data.coder_workspace_owner.current
    values = { id = "11111111-1111-4111-8111-111111111111", name = "other", login_type = "password" }
  }
  expect_failures = [terraform_data.pilot_owner_guard]
}
