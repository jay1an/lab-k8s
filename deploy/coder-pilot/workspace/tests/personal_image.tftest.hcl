mock_provider "coder" {
  mock_data "coder_workspace" { defaults = { id = "99999999-9999-4999-8999-999999999999", name = "review", template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", transition = "start", start_count = 1 } }
  mock_data "coder_workspace_owner" { defaults = { id = "77777777-7777-4777-8777-777777777777", name = "member", login_type = "password" } }
}
mock_provider "kubernetes" {}
mock_provider "external" {
  mock_data "external" { defaults = { result = {
    allow                  = "true", namespace = "coder-u-77777777-7777-4777-8777-777777777777",
    home_claim             = "home-77777777777747778777777777777777", home_volume = "lab-home-77777777777747778777777777777777",
    uid                    = "10001", gid = "10002", build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    reservation_id         = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", spec_revision = "1",
    personal_image_id      = "11111111-1111-4111-8111-111111111111",
    personal_image_ref     = "lab.local/personal@sha256:dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd",
    personal_image_jupyter = "true"
  } } }
}
variables {
  compute_node        = "lab-t4-01"
  workspace_image     = "official@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  enable_jupyterlab   = false
  enable_vscode_web   = true
  available_gpu_model = "none"
  available_gpu_count = 0
  gpu_model           = "none"
  gpu_pool            = "gpu-standard"
}
override_data {
  target = data.coder_parameter.cpu
  values = { value = "2" }
}
override_data {
  target = data.coder_parameter.memory
  values = { value = "4" }
}
override_data {
  target = data.coder_parameter.host
  values = { value = "auto" }
}
override_data {
  target = data.coder_parameter.gpu_count
  values = { value = "0" }
}
run "empty_personal_id_keeps_official_image" {
  command = plan
  override_data {
    target = data.coder_parameter.personal_image_id
    values = { value = "" }
  }
  assert {
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].image == var.workspace_image
    error_message = "empty personal image id must keep the official image"
  }
  assert {
    condition     = length(coder_script.jupyterlab) == 0
    error_message = "empty personal id must keep official Jupyter behavior"
  }
}
run "personal_image_uses_trusted_ref_and_jupyter" {
  command = plan
  override_data {
    target = data.coder_parameter.personal_image_id
    values = { value = "11111111-1111-4111-8111-111111111111" }
  }
  assert {
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].image == "lab.local/personal@sha256:dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"
    error_message = "personal image must use the helper-approved ref"
  }
  assert {
    condition     = length(coder_script.jupyterlab) == 1 && length(coder_app.jupyterlab) == 1
    error_message = "personal helper jupyter=true must enable Jupyter"
  }
  assert {
    condition     = one([for e in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].env : e.value if e.name == "LAB_ENV_PERSONAL_IMAGE_ID"]) == "11111111-1111-4111-8111-111111111111"
    error_message = "personal image id must reach the container environment"
  }
}
run "personal_image_missing_helper_is_rejected" {
  command = plan
  override_data {
    target = data.coder_parameter.personal_image_id
    values = { value = "22222222-2222-4222-8222-222222222222" }
  }
  override_data {
    target = data.external.lab_policy_admit[0]
    values = { result = {
      allow          = "true", namespace = "coder-u-77777777-7777-4777-8777-777777777777",
      home_claim     = "home-77777777777747778777777777777777", home_volume = "lab-home-77777777777747778777777777777777",
      uid            = "10001", gid = "10002", build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      reservation_id = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", spec_revision = "1"
    } }
  }
  expect_failures = [terraform_data.personal_image_gate]
}
