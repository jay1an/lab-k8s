mock_provider "coder" {
  mock_data "coder_workspace" {
    defaults = {
      id          = "99999999-9999-4999-8999-999999999999", name = "review",
      template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", transition = "start", start_count = 1
    }
  }
  mock_data "coder_workspace_owner" {
    defaults = { id = "77777777-7777-4777-8777-777777777777", name = "member", login_type = "password" }
  }
}
mock_provider "kubernetes" {}

variables {
  compute_node            = "lab-t4-01"
  alternate_compute_nodes = ["lab-t4-02"]
  workspace_image         = "lab.local/workspace-cpu@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  available_gpu_model     = "Tesla-T4"
  available_gpu_count     = 2
  gpu_model               = "Tesla-T4"
  gpu_pool                = "gpu-standard"
  lab_policy_helper       = "tests/fixtures/gpu-admit-valid.sh"
}
override_data {
  target = data.external.build_context
  values = { result = { build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" } }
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
  values = { value = "1" }
}

override_data {
  target = data.coder_parameter.personal_image_id
  values = { value = "" }
}

run "trusted_gpu_binding_reaches_the_pod" {
  command = plan
  assert {
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].node_selector["lab.example/gpu-model"] == "Tesla-T4"
    error_message = "the trusted helper selector must become the pod nodeSelector"
  }
  assert {
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].runtime_class_name == "nvidia"
    error_message = "a GPU pod must keep the nvidia runtime class"
  }
  assert {
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].resources[0].limits["nvidia.com/gpu"] == "1"
    error_message = "the pod must request exactly the authorised card count"
  }
  assert {
    condition     = terraform_data.gpu_binding[0].input.type_id == "tesla-t4-16gb"
    error_message = "the logical type id must come from the helper output"
  }
}

run "missing_gpu_type_is_rejected" {
  command = plan
  variables {
    lab_policy_helper = "tests/fixtures/gpu-admit-missing.sh"
  }
  expect_failures = [terraform_data.gpu_binding]
}

run "untrusted_selector_is_rejected" {
  command = plan
  variables {
    lab_policy_helper = "tests/fixtures/gpu-admit-badselector.sh"
  }
  expect_failures = [terraform_data.gpu_binding]
}

run "count_conflict_is_rejected" {
  command = plan
  variables {
    lab_policy_helper = "tests/fixtures/gpu-admit-countconflict.sh"
  }
  expect_failures = [terraform_data.gpu_binding]
}
