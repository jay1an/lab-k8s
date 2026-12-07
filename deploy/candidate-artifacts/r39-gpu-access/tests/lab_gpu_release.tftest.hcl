mock_provider "coder" {
  mock_data "coder_workspace" {
    defaults = { id = "99999999-9999-4999-8999-999999999999", name = "review", template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", transition = "start", start_count = 1 }
  }
  mock_data "coder_workspace_owner" {
    defaults = { id = "55555555-5555-4555-8555-555555555555", name = "release-member", login_type = "password" }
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
  pilot_owner_only        = false
  pilot_owner_ids         = []
  template_enabled        = true
  scratch_storage_class   = ""
  coder_public_gateway_ip = "192.168.1.205"
  public_volume_claims    = {}
  lab_policy_helper       = "tests/fixtures/gpu-admit-valid.sh"
}

run "release_approved_one_card" {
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
    condition     = length(data.external.lab_policy_admit) == 1
    error_message = "release gate must be invoked"
  }
  assert {
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].resources[0].limits["nvidia.com/gpu"] == "1"
    error_message = "approved one-card start must request one GPU"
  }
}

run "release_approved_two_cards" {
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
    error_message = "approved two-card start must request two GPUs in one Pod"
  }
}

run "release_cpu_member" {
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
    error_message = "CPU start must stay CPU without the GPU RuntimeClass"
  }
}
