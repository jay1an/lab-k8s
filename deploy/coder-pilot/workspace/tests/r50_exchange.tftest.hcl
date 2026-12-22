mock_provider "coder" {
  mock_data "coder_workspace" { defaults = { id = "99999999-9999-4999-8999-999999999999", name = "review", template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", transition = "start", start_count = 1 } }
  mock_data "coder_workspace_owner" { defaults = { id = "77777777-7777-4777-8777-777777777777", name = "member", login_type = "password" } }
}
mock_provider "kubernetes" {}
mock_provider "external" {
  mock_data "external" { defaults = { result = {
    allow               = "true", namespace = "coder-u-77777777-7777-4777-8777-777777777777",
    home_claim          = "home-77777777777747778777777777777777", home_volume = "lab-home-77777777777747778777777777777777",
    uid                 = "10001", gid = "10001", build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    reservation_id      = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", spec_revision = "1",
    exchange_ready      = "true", exchange_claim = "exchange-11111111111111111111111111111111",
    exchange_storage_id = "11111111111111111111111111111111", exchange_generation = "3"
  } } }
}
variables {
  compute_node    = "lab-t4-01"
  workspace_image = "workspace@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  enable_exchange = true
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

run "ready_exchange_mounts_at_exchange" {
  command = plan
  assert {
    condition = anytrue([
      for v in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].volume :
      try(v.persistent_volume_claim[0].claim_name, "") == "exchange-11111111111111111111111111111111"
    ])
    error_message = "the owner's exchange claim must be mounted"
  }
  assert {
    condition = anytrue([
      for m in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].volume_mount :
      try(m.mount_path, "") == "/exchange" && m.read_only == false && try(m.sub_path, "") == "files"
    ])
    error_message = "exchange must be mounted read-write at /exchange"
  }
  assert {
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].metadata[0].labels["lab.example/storage-id"] == "11111111111111111111111111111111" && kubernetes_deployment_v1.workspace[0].spec[0].template[0].metadata[0].labels["lab.example/exchange-generation"] == "3"
    error_message = "exchange storage and generation labels must reach the workload"
  }
  assert {
    condition = alltrue([
      for v in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].volume :
      try(v.persistent_volume_claim[0].claim_name, "") != "exchange-11111111111111111111111111111111" || length(try(v.empty_dir, [])) == 0
    ])
    error_message = "exchange must not use an empty-dir fallback"
  }
}

run "pending_exchange_does_not_mount" {
  command = plan
  variables { enable_exchange = true }
  override_data {
    target = data.external.lab_policy_admit[0]
    values = { result = {
      allow          = "true", namespace = "coder-u-77777777-7777-4777-8777-777777777777",
      home_claim     = "home-77777777777747778777777777777777", home_volume = "lab-home-77777777777747778777777777777777",
      uid            = "10001", gid = "10001", build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      reservation_id = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", spec_revision = "1",
      exchange_ready = "false", exchange_claim = "", exchange_storage_id = "11111111111111111111111111111111", exchange_generation = "1"
    } }
  }
  assert {
    condition = !anytrue([
      for v in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].volume :
      try(v.persistent_volume_claim[0].claim_name, "") == "exchange-11111111111111111111111111111111"
    ])
    error_message = "pending exchange must not mount the claim"
  }
}

run "disabled_exchange_keeps_legacy_template" {
  command = plan
  variables { enable_exchange = false }
  assert {
    condition = !anytrue([
      for m in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].volume_mount :
      try(m.mount_path, "") == "/exchange"
    ])
    error_message = "default-off template must not add /exchange"
  }
}

run "wrong_exchange_claim_is_rejected" {
  command = plan
  variables { enable_exchange = true }
  override_data {
    target = data.external.lab_policy_admit[0]
    values = { result = {
      allow               = "true", namespace = "coder-u-77777777-7777-4777-8777-777777777777",
      home_claim          = "home-77777777777747778777777777777777", home_volume = "lab-home-77777777777747778777777777777777",
      uid                 = "10001", gid = "10001", build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      reservation_id      = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", spec_revision = "1",
      exchange_ready      = "true", exchange_claim = "exchange-22222222222222222222222222222222",
      exchange_storage_id = "11111111111111111111111111111111", exchange_generation = "1"
    } }
  }
  expect_failures = [kubernetes_deployment_v1.workspace]
}
