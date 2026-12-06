mock_provider "coder" {
  mock_data "coder_workspace" {
    defaults = { id = "99999999-9999-4999-8999-999999999999", name = "review", template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", transition = "start", start_count = 1 }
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
  available_gpu_count     = 2
  gpu_model               = "Tesla-T4"
  gpu_pool                = "gpu-standard"
  approved_gpu_type_ids   = ["tesla-t4-16gb"]
  environment_gpu_models  = { "gpu-t4-pytorch-r33" = ["tesla-t4-16gb"] }
  pool_label_key          = "lab.example/pool"
  gpu_runtime_class       = "lab-nvidia-workspace"
  pilot_owner_ids         = ["0a985f29-705f-46bb-bf6d-caf0e8915d62"]
  scratch_storage_class   = ""
  coder_public_gateway_ip = "192.168.1.205"
  public_volume_claims    = { "0a985f29-705f-46bb-bf6d-caf0e8915d62" = [] }
  personal_homes = {
    "0a985f29-705f-46bb-bf6d-caf0e8915d62" = {
      namespace       = "coder-u-0a985f29-705f-46bb-bf6d-caf0e8915d62"
      claim           = "home-0a985f29705f46bbbf6dcaf0e8915d62"
      uid             = 10001
      tier            = "gpu"
      gpu_standard    = 2
      gpu_premium     = 0
      scratch_class   = ""
      scratch_max_gib = 0
    }
  }
  lab_policy_helper = "tests/fixtures/gpu-admit-valid.sh"
}

run "one_card_same_node" {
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
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].resources[0].limits["nvidia.com/gpu"] == "1"
    error_message = "one-card profile must request one card"
  }
}

run "two_cards_same_pod_same_node_selector" {
  command = plan
  variables { lab_policy_helper = "tests/fixtures/gpu-admit-two.sh" }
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
    values = { value = "2" }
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
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].resources[0].limits["nvidia.com/gpu"] == "2"
    error_message = "two-card build must be one Pod with a 2-GPU request"
  }
  assert {
    condition     = length([for v in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].volume : v if v.name == "gpu"]) == 0
    error_message = "no per-card volume may split placement"
  }
}

run "three_cards_rejected_by_admission_shape" {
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
    values = { value = "3" }
  }
  override_data {
    target = data.coder_parameter.gpu_type_id
    values = { value = "tesla-t4-16gb" }
  }
  override_data {
    target = data.external.build_context
    values = { result = { build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" } }
  }
  expect_failures = [terraform_data.gpu_parameter_guard]
}

run "stop_release_not_blocked_by_tier_guards" {
  command = plan
  override_data {
    target = data.coder_workspace.current
    values = { transition = "stop", start_count = 0 }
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
    values = { value = "3" }
  }
  override_data {
    target = data.coder_parameter.gpu_type_id
    values = { value = "retired-model" }
  }
  override_data {
    target = data.external.build_context
    values = { result = { build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" } }
  }
  assert {
    condition     = !local.has_build_identity || data.coder_workspace.current.transition != "start"
    error_message = "stop must remain a non-start transition"
  }
}
