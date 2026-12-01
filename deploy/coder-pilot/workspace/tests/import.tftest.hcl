mock_provider "coder" {
  mock_data "coder_workspace" {
    defaults = {
      id         = "", name = "", template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
      transition = "start", start_count = 1
    }
  }
  mock_data "coder_workspace_owner" {
    defaults = { id = "", name = "", login_type = "password" }
  }
}
mock_provider "kubernetes" {}
mock_provider "external" {
  mock_data "external" {
    defaults = { result = {
      build_id       = "", allow = "true", namespace = "coder-u-77777777-7777-4777-8777-777777777777",
      home_claim     = "home-77777777777747778777777777777777", home_volume = "lab-home-77777777777747778777777777777777",
      uid            = "10001", gid = "10002", build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      reservation_id = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", spec_revision = "1"
    } }
  }
}
variables {
  compute_node            = "lab-t4-01"
  alternate_compute_nodes = ["lab-t4-02"]
  workspace_image         = "workspace@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  public_volume_claims = {
    "77777777-7777-4777-8777-777777777777" = ["models", "datasets"]
  }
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

run "template_import_plan_skips_the_gate" {
  command = plan
  override_data {
    target = data.external.build_context
    values = { result = { build_id = "" } }
  }
  assert {
    condition     = length(data.external.lab_policy_admit) == 0
    error_message = "a template import plan has no build identity and must not call the gate"
  }
  assert {
    condition     = length(kubernetes_deployment_v1.workspace) == 1
    error_message = "the import plan still needs a reviewable pod shape"
  }
}

run "real_start_keeps_the_gate" {
  command = plan
  override_data {
    target = data.external.build_context
    values = { result = { build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" } }
  }
  override_data {
    target = data.coder_workspace.current
    values = {
      id          = "99999999-9999-4999-8999-999999999999", name = "review",
      template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", transition = "start", start_count = 1
    }
  }
  override_data {
    target = data.coder_workspace_owner.current
    values = { id = "77777777-7777-4777-8777-777777777777", name = "member", login_type = "password" }
  }
  assert {
    condition     = length(data.external.lab_policy_admit) == 1
    error_message = "a real start must always run the gate"
  }
  assert {
    condition     = length(kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].affinity[0].node_affinity[0].required_during_scheduling_ignored_during_execution[0].node_selector_term[0].match_expressions) == 1
    error_message = "the pod affinity must only keep the hostname allowlist; duplicate control-plane exclusions break the static rules"
  }
  assert {
    condition = (
      kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].affinity[0].node_affinity[0].required_during_scheduling_ignored_during_execution[0].node_selector_term[0].match_expressions[0].key == "kubernetes.io/hostname" &&
      kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].affinity[0].node_affinity[0].required_during_scheduling_ignored_during_execution[0].node_selector_term[0].match_expressions[0].operator == "In" &&
      sort(tolist(kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].affinity[0].node_affinity[0].required_during_scheduling_ignored_during_execution[0].node_selector_term[0].match_expressions[0].values)) == tolist(["lab-t4-01", "lab-t4-02"])
    )
    error_message = "the allowlist must contain exactly the two verified compute nodes"
  }
  assert {
    condition = (
      length([for v in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].volume :
      v if contains(["models", "datasets"], v.name)]) == 2 &&
      length([for mnt in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].volume_mount :
      mnt if contains(["/models", "/datasets"], mnt.mount_path) && mnt.read_only]) == 2
    )
    error_message = "approved public models/datasets must be mounted read-only"
  }
  assert {
    condition = (
      kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].host_aliases[0].ip == "192.168.1.205" &&
      kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].host_aliases[0].hostnames[0] == "coder-candidate.lab.internal"
    )
    error_message = "the pod must resolve the public Coder host to the host gateway"
  }
  assert {
    condition = (
      data.coder_parameter.cpu.display_name == "CPU（vCPU）" &&
      data.coder_parameter.memory.display_name == "内存（GiB）" &&
      data.coder_parameter.host.display_name == "计算节点" &&
      data.coder_parameter.gpu_count.display_name == "GPU 数量" &&
      length([
        for v in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].volume : v if v.name == "scratch"
      ]) == 0 &&
      length([
        for mnt in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].volume_mount : mnt if mnt.mount_path == "/scratch"
      ]) == 0
    )
    error_message = "the new form must be Chinese and must not create or mount Scratch"
  }
  assert {
    condition = length([
      for m in coder_agent.workspace.metadata : m if
      m.key == "workspace_runtime_v1" && m.interval == 60 && m.timeout == 10
    ]) == 1
    error_message = "the agent must expose workspace_runtime_v1 at 60s/10s"
  }
  assert {
    condition = length([
      for m in coder_agent.workspace.metadata : m if
      m.key == "personal_disk_usage_v1" && m.interval == 60 && m.timeout == 3 &&
      can(regex("os\\.statvfs", m.script))
    ]) == 1
    error_message = "the agent must expose the 60s/3s personal_disk_usage_v1 statvfs metadata"
  }
  assert {
    condition = length([
      for e in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].env :
      e.name if contains(["SSL_CERT_FILE", "CURL_CA_BUNDLE"], e.name)
    ]) == 2
    error_message = "both download clients must be configured with the candidate CA bundle"
  }
  assert {
    condition = anytrue([
      for v in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].volume :
      try(v.persistent_volume_claim[0].claim_name, "") == "home-77777777777747778777777777777777"
    ])
    error_message = "the Home claim from the trusted helper must be the mounted volume"
  }
  assert {
    condition = anytrue([
      for m in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].volume_mount :
      try(m.mount_path, "") == "/home/member"
    ])
    error_message = "the Home mount must stay /home/<short name>"
  }
  assert {
    condition = anytrue([
      for e in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].env :
      e.name == "PATH" && can(regex("/tmp/coder-bin", e.value))
    ])
    error_message = "the ordinary terminal PATH must include the installed workspace-status directory"
  }
  assert {
    condition = anytrue([
      for e in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].env :
      e.name == "LAB_WORKSPACE_ID" && e.value == "99999999-9999-4999-8999-999999999999"
    ])
    error_message = "the dev container must receive LAB_WORKSPACE_ID from the official workspace id"
  }
  assert {
    condition = (
      kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].node_selector["lab.example/role"] == "compute" &&
      kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].node_selector["kubernetes.io/arch"] == "amd64"
    )
    error_message = "the compute role and amd64 selectors must stay"
  }
}

run "start_apply_for_state" {
  command = apply
  override_data {
    target = data.external.build_context
    values = { result = { build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" } }
  }
  override_data {
    target = data.coder_workspace.current
    values = {
      id          = "99999999-9999-4999-8999-999999999999", name = "review",
      template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", transition = "start", start_count = 1
    }
  }
  override_data {
    target = data.coder_workspace_owner.current
    values = { id = "77777777-7777-4777-8777-777777777777", name = "member", login_type = "password" }
  }
}

run "stop_with_existing_state_skips_the_gate" {
  command = plan
  override_data {
    target = data.coder_workspace.current
    values = {
      id          = "99999999-9999-4999-8999-999999999999", name = "review",
      template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", transition = "stop", start_count = 0
    }
  }
  override_data {
    target = data.coder_workspace_owner.current
    values = { id = "77777777-7777-4777-8777-777777777777", name = "member", login_type = "password" }
  }
  assert {
    condition     = length(data.external.lab_policy_admit) == 0 && length(kubernetes_deployment_v1.workspace) == 0
    error_message = "a stop with existing state must destroy the workload without a new reservation"
  }
}

run "delete_with_existing_state_skips_the_gate" {
  command = plan
  override_data {
    target = data.coder_workspace.current
    values = {
      id          = "99999999-9999-4999-8999-999999999999", name = "review",
      template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", transition = "delete", start_count = 0
    }
  }
  override_data {
    target = data.coder_workspace_owner.current
    values = { id = "77777777-7777-4777-8777-777777777777", name = "member", login_type = "password" }
  }
  assert {
    condition     = length(data.external.lab_policy_admit) == 0 && length(kubernetes_deployment_v1.workspace) == 0
    error_message = "a delete with existing state must not call the gate"
  }
}
