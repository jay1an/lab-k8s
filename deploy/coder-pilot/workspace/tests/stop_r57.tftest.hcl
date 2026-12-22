mock_provider "coder" {
  mock_data "coder_workspace" { defaults = { id = "99999999-9999-4999-8999-999999999999", name = "review", template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", transition = "stop", start_count = 0 } }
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
run "stop_personal" {
  command = plan
  override_data {
    target = data.coder_parameter.personal_image_id
    values = { value = "11111111-1111-4111-8111-111111111111" }
  }
}
