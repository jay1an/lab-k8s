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
  workspace_image         = "lab.local/workspace-cpu-vscode-web@sha256:8b4e536d0bf65ee5b567ea839a399e6426d71c6ba7483d5f9327fc740fe04bab"
  enable_vscode_web       = true
  enable_jupyterlab       = false
  default_cpu             = "2"
  default_memory          = "4"
  available_gpu_model     = "none"
  available_gpu_count     = 0
  gpu_model               = "none"
  coder_access_host       = "coder.lab.apple1ab.site"
  coder_ca_config_map     = ""
  coder_public_gateway_ip = "192.168.1.205"
}

run "cpu_new_host_system_ca" {
  command = plan
  assert {
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].host_aliases[0].hostnames[0] == "coder.lab.apple1ab.site"
    error_message = "new CPU Pod must resolve the new Coder host"
  }
  assert {
    condition     = length([for v in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].volume : v if try(v.config_map[0].name, "") != ""]) == 0
    error_message = "new CPU Pod must not mount a private CA ConfigMap"
  }
  assert {
    condition     = length([for m in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].volume_mount : m if m.mount_path == "/etc/coder-ca"]) == 0
    error_message = "new CPU Pod must not mount /etc/coder-ca"
  }
  assert {
    condition     = !contains([for h in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].host_aliases : h.hostnames], "coder-candidate.lab.internal")
    error_message = "new CPU Pod must not inherit the legacy host alias"
  }
}

run "cpu_jupyter_follows_environment_map" {
  command = plan
  variables {
    image_catalog = {
      "cpu-dev-diagnostics-r26" = "lab.local/cpu-dev-diag@sha256:9dac23335e7a9af7548a2cb70b8f88d96145dcb372a710a3d20ac0596a764737"
      "cpu-vscode-web-v4-145-2" = "lab.local/workspace-cpu-vscode-web@sha256:8b4e536d0bf65ee5b567ea839a399e6426d71c6ba7483d5f9327fc740fe04bab"
    }
    default_environment = "cpu-dev-diagnostics-r26"
    environment_jupyterlab = {
      "cpu-dev-diagnostics-r26" = true
      "cpu-vscode-web-v4-145-2" = false
    }
  }
  override_data {
    target = data.coder_parameter.environment[0]
    values = { value = "cpu-dev-diagnostics-r26" }
  }

  assert {
    condition     = length(coder_app.jupyterlab) == 1
    error_message = "diagnostics environment must enable JupyterLab"
  }
}

run "cpu_jupyter_off_for_web_environment" {
  command = plan
  variables {
    image_catalog = {
      "cpu-dev-diagnostics-r26" = "lab.local/cpu-dev-diag@sha256:9dac23335e7a9af7548a2cb70b8f88d96145dcb372a710a3d20ac0596a764737"
      "cpu-vscode-web-v4-145-2" = "lab.local/workspace-cpu-vscode-web@sha256:8b4e536d0bf65ee5b567ea839a399e6426d71c6ba7483d5f9327fc740fe04bab"
    }
    default_environment = "cpu-vscode-web-v4-145-2"
    environment_jupyterlab = {
      "cpu-dev-diagnostics-r26" = true
      "cpu-vscode-web-v4-145-2" = false
    }
  }
  override_data {
    target = data.coder_parameter.environment[0]
    values = { value = "cpu-vscode-web-v4-145-2" }
  }

  assert {
    condition     = length(coder_app.jupyterlab) == 0
    error_message = "web environment must disable JupyterLab"
  }
}

run "gpu_new_host_system_ca" {
  command = plan
  variables {
    workspace_image     = "lab.local/gpu-dev@sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed"
    enable_jupyterlab   = true
    default_cpu         = "1"
    default_memory      = "2"
    available_gpu_model = "Tesla-T4"
    available_gpu_count = 1
    gpu_model           = "Tesla-T4"
    gpu_pool            = "gpu-standard"
    lab_policy_helper   = "tests/fixtures/gpu-admit-valid.sh"
  }
  assert {
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].host_aliases[0].hostnames[0] == "coder.lab.apple1ab.site"
    error_message = "new GPU Pod must resolve the new Coder host"
  }
  assert {
    condition     = length([for v in kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].volume : v if try(v.config_map[0].name, "") != ""]) == 0
    error_message = "new GPU Pod must not mount a private CA ConfigMap"
  }
}
