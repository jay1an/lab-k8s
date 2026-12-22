mock_provider "coder" {
  mock_data "coder_workspace" { defaults = { id = "99999999-9999-4999-8999-999999999999", name = "review", template_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", transition = "start", start_count = 1 } }
  mock_data "coder_workspace_owner" { defaults = { id = "77777777-7777-4777-8777-777777777777", name = "member", login_type = "password" } }
}
mock_provider "kubernetes" {}
mock_provider "external" {
  mock_data "external" { defaults = { result = { allow = "true", namespace = "coder-u-77777777-7777-4777-8777-777777777777", home_claim = "home-77777777777747778777777777777777", home_volume = "lab-home-77777777777747778777777777777777", uid = "10001", gid = "10002", build_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", reservation_id = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", spec_revision = "1" } } }
}
variables {
  compute_node      = "lab-t4-01"
  enable_vscode_web = true
  workspace_image   = "workspace@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  image_catalog = {
    "cpu-v1"                  = "synthetic-review.invalid/cpu@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    "jupyter-v2"              = "synthetic-review.invalid/jupyter@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    "cpu-dev-diagnostics-r26" = "synthetic-review.invalid/diag@sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
  }
  environment_jupyterlab = {
    "cpu-v1"                  = false
    "jupyter-v2"              = false
    "cpu-dev-diagnostics-r26" = true
  }
  default_environment = "cpu-v1"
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

override_data {
  target = data.coder_parameter.personal_image_id
  values = { value = "" }
}

run "selects_default_environment" {
  command = plan
  override_data {
    target = data.coder_parameter.environment[0]
    values = { value = "cpu-v1" }
  }
  assert {
    condition     = data.coder_parameter.environment[0].display_name == "环境版本"
    error_message = "the environment version parameter must be Chinese while values stay API values."
  }
  assert {
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].image == var.image_catalog["cpu-v1"]
    error_message = "The approved default environment image must be used."
  }
  assert {
    condition     = length(coder_script.jupyterlab) == 0 && length(coder_app.jupyterlab) == 0 && length(coder_app.vscode_web) == 1
    error_message = "The old VSCode-only environment must not expose Jupyter and must keep VSCode."
  }
}

run "selects_second_environment" {
  command = plan
  override_data {
    target = data.coder_parameter.environment[0]
    values = { value = "jupyter-v2" }
  }
  assert {
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].image == var.image_catalog["jupyter-v2"]
    error_message = "Selecting another catalog version must change the image."
  }
}

run "new_environment_gets_jupyter_and_keeps_vscode" {
  command = plan
  override_data {
    target = data.coder_parameter.environment[0]
    values = { value = "cpu-dev-diagnostics-r26" }
  }
  assert {
    condition = (
      length(coder_script.jupyterlab) == 1 &&
      length(coder_app.jupyterlab) == 1 &&
      length(coder_app.vscode_web) == 1
    )
    error_message = "The new environment must expose Jupyter and retain VSCode; old must not."
  }
  assert {
    condition     = coder_app.jupyterlab[0].url == "http://127.0.0.1:18888/@member/review.workspace/apps/jupyterlab"
    error_message = "Jupyter app must use the correct Coder base path."
  }
}

run "rejects_unknown_environment" {
  command = plan
  override_data {
    target = data.coder_parameter.environment[0]
    values = { value = "not-in-catalog" }
  }
  expect_failures = [kubernetes_deployment_v1.workspace]
}
