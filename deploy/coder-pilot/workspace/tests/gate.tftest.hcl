mock_provider "coder" {
  mock_data "coder_workspace" { defaults = { id = "99999999-9999-4999-8999-999999999999", name = "review", template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", transition = "start", start_count = 1 } }
  mock_data "coder_workspace_owner" { defaults = { id = "77777777-7777-4777-8777-777777777777", name = "member", login_type = "password" } }
}
mock_provider "kubernetes" {}
mock_provider "external" {
  mock_data "external" { defaults = { result = { allow = "true", namespace = "coder-u-77777777-7777-4777-8777-777777777777", home_claim = "home-77777777777747778777777777777777", home_volume = "lab-home-77777777777747778777777777777777", uid = "10001", gid = "10002", build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", reservation_id = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", spec_revision = "1" } } }
}
variables {
  compute_node    = "lab-t4-01"
  workspace_image = "workspace@sha256:0000000000000000000000000000000000000000000000000000000000000000"
}
override_data {
  target = data.coder_parameter.cpu
  values = { value = "1" }
}
override_data {
  target = data.coder_parameter.memory
  values = { value = "1" }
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
  target = data.coder_parameter.personal_image_id
  values = { value = "" }
}

run "new_account_without_legacy_map" {
  command = plan
  assert {
    condition     = length(kubernetes_deployment_v1.workspace) == 1 && length(data.external.lab_policy_admit) == 1
    error_message = "A real start must run the gate and plan a workspace."
  }
  assert {
    condition     = tonumber(kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].security_context[0].run_as_group) == 10002
    error_message = "Use the registered GID, which may differ from UID."
  }
}
run "stop_without_policy" {
  command = plan
  override_data {
    target = data.coder_workspace.current
    values = { id = "99999999-9999-4999-8999-999999999999", name = "review", template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", transition = "stop", start_count = 0 }
  }
  assert {
    condition     = length(data.external.lab_policy_admit) == 0 && length(kubernetes_deployment_v1.workspace) == 0
    error_message = "Stop/Delete must not call policy or retain compute."
  }
}
run "delete_without_policy" {
  command = plan
  override_data {
    target = data.coder_workspace.current
    values = { id = "99999999-9999-4999-8999-999999999999", name = "review", template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", transition = "delete", start_count = 0 }
  }
  assert {
    condition     = length(data.external.lab_policy_admit) == 0 && length(kubernetes_deployment_v1.workspace) == 0
    error_message = "Stop/Delete must not call policy or retain compute."
  }
}
run "denied_gate_blocks_workload" {
  command = plan
  override_data {
    target = data.external.lab_policy_admit[0]
    values = { result = { allow = "false", namespace = "coder-u-77777777-7777-4777-8777-777777777777", home_claim = "home-77777777777747778777777777777777", home_volume = "lab-home-77777777777747778777777777777777", uid = "10001", gid = "10002", build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", reservation_id = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", spec_revision = "1" } }
  }
  expect_failures = [terraform_data.lab_policy_gate]
}
run "missing_identity_is_denied" {
  command = plan
  override_data {
    target = data.external.lab_policy_admit[0]
    values = { result = { allow = "true" } }
  }
  expect_failures = [terraform_data.lab_policy_gate]
}
