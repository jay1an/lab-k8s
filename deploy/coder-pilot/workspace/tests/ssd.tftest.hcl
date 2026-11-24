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
  available_gpu_model     = "none"
  available_gpu_count     = 0
  gpu_model               = "none"
  gpu_pool                = "gpu-standard"
  enable_ssd              = true
  lab_policy_helper       = "tests/fixtures/ssd-valid.sh"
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
  target = data.coder_parameter.scratch_gib
  values = { value = "0" }
}
override_data {
  target = data.coder_parameter.host
  values = { value = "auto" }
}
override_data {
  target = data.coder_parameter.gpu_count
  values = { value = "0" }
}

run "ssd_mount_reaches_work" {
  command = plan
  assert {
    condition = anytrue([
      for v in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].volume :
      try(v.persistent_volume_claim[0].claim_name, "") == "ssd-11111111111141118111111111111111"
    ])
    error_message = "the owner's trusted claim must be the SSD volume"
  }
  assert {
    condition = anytrue([
      for m in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].volume_mount :
      try(m.mount_path, "") == "/work"
    ])
    error_message = "the SSD claim must be mounted at /work"
  }
  assert {
    condition     = length(kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].affinity[0].node_affinity[0].required_during_scheduling_ignored_during_execution[0].node_selector_term[0].match_expressions) == 1
    error_message = "SSD must not add a local-PV node affinity"
  }
}

run "missing_claim_is_rejected" {
  command = plan
  variables {
    lab_policy_helper = "tests/fixtures/ssd-missing.sh"
  }
  expect_failures = [terraform_data.ssd_binding]
}

run "not_ready_is_rejected" {
  command = plan
  variables {
    lab_policy_helper = "tests/fixtures/ssd-notready.sh"
  }
  expect_failures = [terraform_data.ssd_binding]
}

run "positive_scratch_is_rejected" {
  command = plan
  override_data {
    target = data.coder_parameter.scratch_gib
    values = { value = "1" }
  }
  expect_failures = [terraform_data.scratch_guard, kubernetes_deployment_v1.workspace]
}
