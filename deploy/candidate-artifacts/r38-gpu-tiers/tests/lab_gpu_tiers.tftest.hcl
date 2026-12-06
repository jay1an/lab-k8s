mock_provider "coder" {
  mock_data "coder_workspace" {
    defaults = {
      id          = "99999999-9999-4999-8999-999999999999", name = "review",
      template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", transition = "start", start_count = 1
    }
  }
  mock_data "coder_workspace_owner" {
    defaults = { id = "0a985f29-705f-46bb-bf6d-caf0e8915d62", name = "member", login_type = "password" }
  }
}
mock_provider "kubernetes" {}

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
  approved_gpu_type_ids   = ["tesla-t4-16gb", "tesla-t4-16gb-alt"]
  environment_gpu_models  = { "gpu-t4-pytorch-r33" = ["tesla-t4-16gb", "tesla-t4-16gb-alt"] }
  pool_label_key          = "lab.example/pool"
  gpu_runtime_class       = "lab-nvidia-workspace"
  pilot_owner_ids         = ["0a985f29-705f-46bb-bf6d-caf0e8915d62"]
  scratch_storage_class   = ""
  coder_public_gateway_ip = "192.168.1.205"
  public_volume_claims    = { "0a985f29-705f-46bb-bf6d-caf0e8915d62" = ["models", "datasets"] }
  lab_policy_helper       = "tests/fixtures/gpu-admit-valid.sh"
}

run "unlisted_owner_rejected" {
  command = plan
  override_data {
    target = data.coder_workspace_owner.current
    values = { id = "55555555-5555-4555-8555-555555555555", name = "other", login_type = "password" }
  }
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
    target = data.coder_parameter.gpu_type_id
    values = { value = "tesla-t4-16gb" }
  }
  override_data {
    target = data.external.build_context
    values = { result = { build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" } }
  }
  expect_failures = [terraform_data.pilot_owner_guard]
}

run "approved_standard_tier_build" {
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
    target = data.coder_parameter.gpu_type_id
    values = { value = "tesla-t4-16gb" }
  }
  override_data {
    target = data.external.build_context
    values = { result = { build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" } }
  }
  assert {
    condition     = length(data.coder_parameter.gpu_type_id.option) == 2
    error_message = "the same tier must offer both approved synthetic models"
  }
  assert {
    condition     = length(data.external.lab_policy_admit) == 1
    error_message = "the GPU gate must be invoked for a real build"
  }
  assert {
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].runtime_class_name == "lab-nvidia-workspace"
    error_message = "T4 template must use the independent RuntimeClass"
  }
  assert {
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].resources[0].limits["nvidia.com/gpu"] == "1"
    error_message = "T4 template must request one card"
  }
  assert {
    condition     = length(coder_app.jupyterlab) == 1 && length(coder_app.vscode_web) == 1
    error_message = "JupyterLab and VS Code must remain"
  }
  assert {
    condition     = length([for v in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].volume : v if contains(["models", "datasets"], v.name)]) == 2
    error_message = "public read-only claims must remain"
  }
}

run "wrong_model_rejected" {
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
    target = data.coder_parameter.gpu_type_id
    values = { value = "rtx-4090-24gb" }
  }
  override_data {
    target = data.external.build_context
    values = { result = { build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" } }
  }
  expect_failures = [terraform_data.gpu_parameter_guard, terraform_data.gpu_environment_guard]
}

run "wrong_environment_rejected" {
  command = plan
  variables {
    environment_gpu_models = {}
  }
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
    target = data.coder_parameter.gpu_type_id
    values = { value = "tesla-t4-16gb" }
  }
  override_data {
    target = data.external.build_context
    values = { result = { build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" } }
  }
  expect_failures = [terraform_data.gpu_environment_guard]
}

run "cpu_unlisted_owner_starts" {
  command = plan
  override_data {
    target = data.coder_workspace_owner.current
    values = { id = "55555555-5555-4555-8555-555555555555", name = "cpu-member", login_type = "password" }
  }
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
    values = { value = "0" }
  }
  override_data {
    target = data.coder_parameter.gpu_type_id
    values = { value = "tesla-t4-16gb" }
  }
  override_data {
    target = data.external.build_context
    values = { result = { build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" } }
  }
  assert {
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].runtime_class_name == null
    error_message = "CPU start must not require the GPU pilot owner list"
  }
}

run "premium_disabled_rejected" {
  command = plan
  variables {
    template_enabled = false
  }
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
    values = { value = "0" }
  }
  override_data {
    target = data.coder_parameter.gpu_type_id
    values = { value = "tesla-t4-16gb" }
  }
  override_data {
    target = data.external.build_context
    values = { result = { build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" } }
  }
  expect_failures = [terraform_data.pilot_owner_guard]
}

run "cpu_branch" {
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
    values = { value = "0" }
  }
  override_data {
    target = data.coder_parameter.gpu_type_id
    values = { value = "tesla-t4-16gb" }
  }
  override_data {
    target = data.external.build_context
    values = { result = { build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" } }
  }
  assert {
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].runtime_class_name == null
    error_message = "CPU branch must not use GPU RuntimeClass"
  }
  assert {
    condition     = length(terraform_data.gpu_binding) == 0
    error_message = "CPU branch must not create a GPU binding"
  }
}
