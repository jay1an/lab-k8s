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
mock_provider "external" {
  mock_data "external" {
    defaults = { result = {
      build_id   = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", allow = "true",
      namespace  = "coder-u-77777777-7777-4777-8777-777777777777",
      home_claim = "home-77777777777747778777777777777777", home_volume = "lab-home-77777777777747778777777777777777",
      uid        = "10001", gid = "10002", reservation_id = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", spec_revision = "1"
    } }
  }
}
variables {
  compute_node            = "lab-t4-01"
  alternate_compute_nodes = ["lab-t4-02"]
  workspace_image         = "lab.local/workspace-jupyterlab@sha256:78d108b3bb9449548985778535e7038741af97953f24d8cb0e9c60fe9482d092"
  enable_jupyterlab       = true
  jupyter_subdomain       = false
  available_gpu_model     = "none"
  available_gpu_count     = 0
  gpu_model               = "none"
  gpu_pool                = "gpu-standard"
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

run "cpu_jupyter_uses_same_origin_path" {
  command = plan
  assert {
    condition     = coder_app.jupyterlab[0].subdomain == false
    error_message = "the CPU Jupyter profile must use the same-origin path proxy"
  }
  assert {
    condition     = strcontains(coder_script.jupyterlab[0].script, "--ServerApp.base_url=\"/@member/review.workspace/apps/jupyterlab/\"")
    error_message = "Jupyter must be started with the exact proxied base_url"
  }
  assert {
    condition     = coder_app.jupyterlab[0].url == "http://127.0.0.1:18888/@member/review.workspace/apps/jupyterlab"
    error_message = "the upstream app URL must include the base path Coder strips before forwarding"
  }
  assert {
    condition     = one([for h in coder_app.jupyterlab[0].healthcheck : h.url]) == "http://127.0.0.1:18888/@member/review.workspace/apps/jupyterlab/api/status"
    error_message = "the healthcheck must hit the same base path (root /api/status is 404)"
  }
  assert {
    condition     = kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].runtime_class_name == null
    error_message = "a CPU-only Jupyter template must not request the nvidia runtime class"
  }
  assert {
    condition     = length(kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].toleration) == 0
    error_message = "a CPU-only Jupyter template must not tolerate GPU pool taints"
  }
  assert {
    condition     = !contains(keys(kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].node_selector), "lab.example/gpu-model")
    error_message = "a CPU-only Jupyter template must not select a GPU model"
  }
  assert {
    condition     = !contains(keys(kubernetes_deployment_v1.workspace[0].spec[0].template[0].spec[0].container[0].resources[0].limits), "nvidia.com/gpu")
    error_message = "a CPU-only Jupyter template must not request GPUs"
  }
}

run "subdomain_mode_uses_the_root_base" {
  command = plan
  variables {
    jupyter_subdomain = true
  }
  assert {
    condition     = coder_app.jupyterlab[0].subdomain == true && coder_app.jupyterlab[0].url == "http://127.0.0.1:18888"
    error_message = "a subdomain app must use the root upstream URL"
  }
  assert {
    condition     = strcontains(coder_script.jupyterlab[0].script, "--ServerApp.base_url=\"/\"")
    error_message = "a subdomain app must start Jupyter at the root base_url"
  }
}
