terraform {
  required_providers {
    coder = {
      source  = "coder/coder"
      version = "2.20.0"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "2.38.0"
    }
    external = {
      source  = "hashicorp/external"
      version = "2.3.4"
    }
  }
}

# Namespace, PVC and POSIX identity all come from the trusted account mapping
# below. Nothing in this template accepts a namespace, PVC name, UID or
# approval flag from the workspace form: those are server-side records.
provider "kubernetes" {}

variable "compute_node" {
  description = "Compute node checked for the workspace image and NFS CSI."
  type        = string
}

variable "alternate_compute_nodes" {
  description = "Additional nodes verified for this image and the same GPU model and count."
  type        = set(string)
  default     = []
  validation {
    condition = alltrue([
      for node in var.alternate_compute_nodes : node != "auto" && can(regex("^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$", node))
    ])
    error_message = "Use valid Kubernetes hostnames for additional compute nodes."
  }
}

variable "workspace_image" {
  description = "Approved Linux amd64 workspace image, pinned by digest."
  type        = string
  validation {
    condition     = can(regex("@sha256:[a-f0-9]{64}$", var.workspace_image))
    error_message = "Specify a workspace image by digest."
  }
}

variable "personal_homes" {
  description = "Trusted per-account binding keyed by immutable Coder user ID: namespace, home claim, POSIX ID, tier and budgets. Rendered by the account/storage service, never by the workspace form."
  type = map(object({
    namespace       = string
    claim           = string
    uid             = number
    tier            = string
    gpu_standard    = number
    gpu_premium     = number
    scratch_class   = string
    scratch_max_gib = number
  }))
  default = {}
  validation {
    condition = alltrue([
      for user_id, home in var.personal_homes :
      can(regex("^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", user_id)) &&
      home.namespace == "coder-u-${user_id}" &&
      can(regex("^[a-z0-9]([-a-z0-9.]*[a-z0-9])?$", home.claim)) &&
      home.claim != "coder-template-preview-only" &&
      # ADR-002 freezes the personal claim name: home-<uuid32>.
      home.claim == "home-${replace(user_id, "-", "")}" &&
      home.uid >= 10000 && home.uid < 2147483647 && floor(home.uid) == home.uid &&
      contains(["basic", "gpu", "advanced"], home.tier) &&
      home.gpu_standard >= 0 && home.gpu_premium >= 0 &&
      floor(home.gpu_standard) == home.gpu_standard && floor(home.gpu_premium) == home.gpu_premium &&
      (home.scratch_class == "" || can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", home.scratch_class))) &&
      home.scratch_max_gib >= 0 && floor(home.scratch_max_gib) == home.scratch_max_gib
    ]) && length(distinct([for home in var.personal_homes : home.claim])) == length(var.personal_homes) && length(distinct([for home in var.personal_homes : home.uid])) == length(var.personal_homes)
    error_message = "Each account needs a unique coder-u-<uuid> namespace, a unique home claim and a unique non-root POSIX ID."
  }
}

variable "gpu_model" {
  description = "Checked lab.example/gpu-model label for the default GPU selection. None defaults to CPU."
  type        = string
  default     = "none"
  validation {
    condition     = var.gpu_model == "none" || var.gpu_model == var.available_gpu_model
    error_message = "The default GPU model must be available on the selected compute node."
  }
}

variable "approved_gpu_type_ids" {
  description = "Administrator-approved logical GPU model IDs for this template tier. The member may choose only these values."
  type        = set(string)
  default     = ["tesla-t4-16gb"]
  validation {
    condition = length(var.approved_gpu_type_ids) > 0 && alltrue([
      for id in var.approved_gpu_type_ids : can(regex("^[a-z0-9][a-z0-9-]{1,63}$", id))
    ])
    error_message = "Each tier needs at least one canonical approved GPU type id."
  }
}

variable "environment_gpu_models" {
  description = "Admin-owned environment -> compatible approved GPU model IDs. Used to reject an incompatible image/model before admission."
  type        = map(list(string))
  default     = {}
  validation {
    condition = alltrue([
      for env, models in var.environment_gpu_models :
      contains(keys(var.image_catalog), env) &&
      alltrue([for model in models : contains(var.approved_gpu_type_ids, model)])
    ])
    error_message = "environment_gpu_models keys must be catalog environments and values must be approved models."
  }
}

variable "template_enabled" {
  description = "Set false to close a tier until W2 registers hardware/models; template import still plans."
  type        = bool
  default     = true
}

variable "pilot_owner_only" {
  description = "Restrict GPU starts to pilot_owner_ids. The formal release profile sets false and relies on Policy admission for all approved members."
  type        = bool
  default     = true
}

variable "pilot_owner_ids" {
  description = "Coder account UUIDs authorised to start this template. Supplied by the template administrator."
  type        = set(string)
  default     = []
  validation {
    condition     = alltrue([for id in var.pilot_owner_ids : can(regex("^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$", id))])
    error_message = "Pilot owner IDs must be canonical Coder UUIDs."
  }
}

variable "gpu_runtime_class" {
  description = "Independent RuntimeClass for GPU workspaces; handler nvidia, no RuntimeClass scheduling tolerations."
  type        = string
  default     = "lab-nvidia-workspace"
  validation {
    condition     = var.gpu_runtime_class == "lab-nvidia-workspace"
    error_message = "Only the approved lab-nvidia-workspace RuntimeClass is allowed."
  }
}

variable "available_gpu_model" {
  description = "Verified GPU model label on the compute node. Use none on CPU-only nodes."
  type        = string
  default     = "none"
}

variable "available_gpu_count" {
  description = "Verified number of whole GPUs registered on the compute node."
  type        = number
  default     = 0
  validation {
    condition     = var.available_gpu_count >= 0 && var.available_gpu_count <= 64 && floor(var.available_gpu_count) == var.available_gpu_count && (var.available_gpu_count == 0) == (var.available_gpu_model == "none")
    error_message = "Set a whole GPU count and its verified model together."
  }
}

variable "gpu_pool" {
  description = "Compute pool served by the selected GPU model: gpu-standard (T4 today) or gpu-premium (no hardware yet)."
  type        = string
  default     = "gpu-standard"
  validation {
    condition     = contains(["gpu-standard", "gpu-premium"], var.gpu_pool)
    error_message = "Unsupported GPU pool."
  }
}

variable "pool_label_key" {
  description = "Node label used to pin the pool, for example lab.example/pool. Empty keeps the template working before the pool labels exist."
  type        = string
  default     = ""
  validation {
    condition     = var.pool_label_key == "" || can(regex("^[a-z0-9]([-a-z0-9.]*/)?[a-z0-9]([-a-z0-9.]*[a-z0-9])?$", var.pool_label_key))
    error_message = "Use a valid node label key, or leave it empty."
  }
}

variable "gpu_pool_taint_key" {
  description = "Taint key placed on GPU pool nodes, for example lab.example/pool. Empty means the cluster has not tainted the pool yet."
  type        = string
  default     = ""
}

variable "scratch_storage_class" {
  description = "Storage class backed by the compute-node data SSD. Empty means scratch is not available yet."
  type        = string
  default     = ""
}

variable "scratch_supply_ready" {
  description = "Set only after the scratch supply chain (provisioner, hard quota, reclaim) has been verified with W1. Until then a workspace cannot request scratch."
  type        = bool
  default     = false
}

variable "lab_policy_helper" {
  description = "Helper binary used by the admission gate. Use an absolute path on the provisioner runtime pack (for example /opt/lab/runtime/bin/lab-policy-helper) or a name resolvable on PATH."
  type        = string
  default     = "lab-policy-helper"
  validation {
    condition     = can(regex("^(/|[A-Za-z0-9._-]+)[A-Za-z0-9._/-]*$", var.lab_policy_helper)) && !strcontains(var.lab_policy_helper, "..")
    error_message = "Use a plain or absolute helper path without traversal."
  }
}

variable "default_cpu" {
  description = "Default CPU quantity for the create form. CPU-only profiles set this to 2."
  type        = string
  default     = "0.5"
  validation {
    condition     = can(regex("^([1-9][0-9]*m|([0-9]+)([.][0-9]{1,3})?)$", var.default_cpu))
    error_message = "Use a positive CPU quantity such as 2, 0.75 or 500m."
  }
}

variable "default_memory" {
  description = "Default memory in GiB for the create form. CPU-only profiles set this to 4."
  type        = string
  default     = "1"
  validation {
    condition     = can(regex("^([0-9]+)([.][0-9]{1,3})?(Gi)?$", var.default_memory))
    error_message = "Use a positive GiB quantity such as 4 or 2.5."
  }
}

variable "image_catalog" {
  description = "Approved environment versions mapped to digest-pinned images. Only these keys are offered to members; the image itself is never a user input."
  type        = map(string)
  default     = {}
  validation {
    condition = alltrue([
      for name, image in var.image_catalog :
      can(regex("^[a-z0-9]([a-z0-9-]*[a-z0-9])?$", name)) && can(regex("@sha256:[0-9a-f]{64}$", image))
    ])
    error_message = "Each catalog entry needs a DNS-label version and a digest-pinned image."
  }
}

variable "default_environment" {
  description = "Approved environment version preselected in the create form. Must be a key of image_catalog when the catalog is used."
  type        = string
  default     = ""
}

variable "public_volume_claims" {
  description = "Admin-approved, owner-scoped read-only public claims. Only exact models/datasets claims are accepted; unknown owners get none."
  type        = map(list(string))
  default     = {}
  validation {
    condition = alltrue([
      for owner, claims in var.public_volume_claims :
      can(regex("^[0-9a-f-]{36}$", owner)) &&
      alltrue([for claim in claims : contains(["models", "datasets"], claim)]) &&
      length(claims) == length(distinct(claims))
    ])
    error_message = "public_volume_claims must map canonical owner UUIDs to distinct models/datasets claims."
  }
}

variable "enable_public_volumes" {
  description = "Mount the shared read-only datasets/models volumes. The minimal CPU pilot keeps this false and depends only on the personal Home."
  type        = bool
  default     = false
}

variable "enable_ssd" {
  description = "Mount the owner's registered SSD claim at /work. Requires the trusted helper SSD fields."
  type        = bool
  default     = false
}

variable "jupyter_subdomain" {
  description = "Serve JupyterLab on a wildcard subdomain. The CPU pilot keeps this false and uses the same-origin path proxy."
  type        = bool
  default     = false
}

variable "coder_access_host" {
  description = "Public Coder hostname the workspace agent must resolve (browser origin unchanged)."
  type        = string
  default     = "coder-candidate.lab.internal"
  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?(\\.[a-z0-9]([-a-z0-9]*[a-z0-9])?)+$", var.coder_access_host))
    error_message = "Use a DNS hostname for the Coder access host."
  }
}

variable "coder_public_gateway_ip" {
  description = "Cluster-reachable address of the Coder public entry (the host gateway serving the candidate certificate)."
  type        = string
  default     = "192.168.1.205"
  validation {
    condition     = can(regex("^([0-9]{1,3}\\.){3}[0-9]{1,3}$", var.coder_public_gateway_ip))
    error_message = "Use an IPv4 address for the Coder gateway."
  }
}

variable "coder_ca_config_map" {
  description = "Name of an existing ConfigMap with the public candidate CA (key ca.pem) in the workspace namespace. The namespace/bootstrap creates it; the provisioner never creates ConfigMaps."
  type        = string
  default     = ""
  validation {
    condition     = var.coder_ca_config_map == "" || can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.coder_ca_config_map))
    error_message = "Use a DNS label for the ConfigMap name or leave empty."
  }
}

variable "enable_vscode_web" {
  description = "Enable the owner-only browser editor on workspace images that ship code-server."
  type        = bool
  default     = false
}

variable "environment_jupyterlab" {
  description = "Admin-only map of approved environment ID -> enable the JupyterLab script/app. Missing catalog environments default to false; the legacy enable_jupyterlab toggle applies only when no image_catalog is used."
  type        = map(bool)
  default     = {}
  validation {
    condition = alltrue([
      for name, enabled in var.environment_jupyterlab :
      contains(keys(var.image_catalog), name)
    ])
    error_message = "Every environment_jupyterlab key must be an approved image_catalog environment ID."
  }
}

variable "enable_jupyterlab" {
  description = "Enable the owner-only browser notebook on workspace images that ship JupyterLab."
  type        = bool
  default     = false
}

data "coder_workspace" "current" {}
data "coder_workspace_owner" "current" {}

# Coder's provisioner exports CODER_WORKSPACE_BUILD_ID for real builds and leaves
# it empty during a template import plan. Reading it here keeps the import plan
# free of the admission gate while every real start still runs it.
data "external" "build_context" {
  program = ["/bin/sh", "-c", "printf '{\"build_id\":\"%s\"}' \"$${CODER_WORKSPACE_BUILD_ID:-}\""]
}

data "coder_parameter" "cpu" {
  name         = "cpu"
  display_name = "CPU（vCPU）"
  description  = "填写所需 CPU，例如 0.75、6 或 500m。个人盘会自动挂载到 /home/<用户名>，容量由管理员在门户配置；这里只选择计算资源，不再申领 Home 或 Scratch。"
  default      = var.default_cpu
  mutable      = false
  validation {
    regex = "^([1-9][0-9]*m|${local.positive_decimal})$"
    error = "请输入正的 CPU 数量（最多三位小数），或使用 500m 这类毫核写法。"
  }
}

data "coder_parameter" "environment" {
  count        = length(var.image_catalog) > 0 ? 1 : 0
  name         = "environment"
  display_name = "环境版本"
  description  = "选择已批准的环境版本；镜像和命名空间不能手工输入。"
  default      = var.default_environment
  mutable      = false
  dynamic "option" {
    for_each = sort(keys(var.image_catalog))
    content {
      name  = "环境 ${option.value}"
      value = option.value
    }
  }
}

data "coder_parameter" "memory" {
  name         = "memory"
  display_name = "内存（GiB）"
  description  = "填写所需内存（GiB），例如 2.5 或 16。个人盘容量不在这里申领。"
  default      = var.default_memory
  mutable      = false
  validation {
    regex = "^(${local.positive_decimal})(Gi)?$"
    error = "请输入正的 GiB 数量（最多三位小数）。"
  }
}

data "coder_parameter" "host" {
  name         = "host"
  display_name = "计算节点"
  description  = "选择计算节点，或让 Kubernetes 自动选择资源足够的节点；可在集群页面查看当前分配。"
  default      = "auto"
  mutable      = false
  order        = 4

  option {
    name        = "自动选择"
    description = "由 Kubernetes 选择任一可用节点。"
    value       = "auto"
  }

  dynamic "option" {
    for_each = local.compute_nodes
    content {
      name        = option.value
      description = var.available_gpu_count == 0 ? "CPU 工作区" : "${var.available_gpu_count} × ${var.available_gpu_model}"
      value       = option.value
    }
  }
}

data "coder_parameter" "gpu_count" {
  name         = "gpu_count"
  display_name = "GPU 数量"
  description  = "按型号和数量选择整卡 GPU；授权检查在准入阶段完成，不在此表单决定。"
  default      = var.gpu_model == "none" ? "0" : "1"
  mutable      = false
  order        = 5

  option {
    name  = "不使用 GPU"
    value = "0"
  }

  dynamic "option" {
    for_each = range(1, var.available_gpu_count + 1)
    content {
      name  = "${option.value} × ${var.available_gpu_model}"
      value = tostring(option.value)
    }
  }
}

data "coder_parameter" "gpu_type_id" {
  name         = "gpu_type_id"
  display_name = "GPU 型号"
  description  = "选择本等级已批准的 GPU 型号；调度、显存和卡数仍由 Policy 校验。"
  default      = sort(tolist(var.approved_gpu_type_ids))[0]
  mutable      = false
  order        = 6

  dynamic "option" {
    for_each = sort(tolist(var.approved_gpu_type_ids))
    content {
      name  = option.value
      value = option.value
    }
  }
}


resource "coder_agent" "workspace" {
  arch = "amd64"
  os   = "linux"
  dir  = local.home_path

  metadata {
    display_name = "CPU Usage"
    key          = "0_cpu_usage"
    script       = "coder stat cpu"
    interval     = 10
    timeout      = 5
  }
  metadata {
    display_name = "Memory Usage"
    key          = "1_memory_usage"
    script       = "coder stat mem"
    interval     = 10
    timeout      = 5
  }
  metadata {
    display_name = "Compute Node"
    key          = "2_compute_node"
    script       = "printf '%s\\n' \"$WORKSPACE_NODE_NAME\""
    interval     = 60
    timeout      = 3
  }
  metadata {
    display_name = "Workspace Network Address"
    key          = "4_workspace_address"
    script       = "printf '%s\\n' \"$WORKSPACE_DNS_NAME\""
    interval     = 60
    timeout      = 3
  }
  metadata {
    display_name = "Personal Disk Usage"
    key          = "personal_disk_usage_v1"
    interval     = 60
    timeout      = 3
    script = templatefile("${path.module}/scripts/personal_disk_usage.sh", {
      owner_id     = local.template_preview ? "template-preview" : data.coder_workspace_owner.current.id
      workspace_id = local.template_preview ? "template-preview" : data.coder_workspace.current.id
      volume_name  = local.home_volume == null ? "" : local.home_volume
      home_path    = local.home_path
    })
  }
  metadata {
    display_name = "Workspace runtime usage"
    key          = "workspace_runtime_v1"
    script       = "workspace-status --format json"
    interval     = 60
    timeout      = 10
  }
  dynamic "metadata" {
    for_each = local.gpu_count == "0" ? [] : [1]
    content {
      display_name = "Allocated GPU Usage"
      key          = "3_gpu_usage"
      script       = <<-SCRIPT
        #!/bin/sh
        set -eu
        nvidia-smi --query-gpu=name,utilization.gpu,memory.used,memory.total --format=csv,noheader,nounits |
          awk -F ', *' -v expected=${local.gpu_count} 'NF == 4 {
            rows[NR] = sprintf("%s: %s%% GPU, %s / %s MiB VRAM", $1, $2, $3, $4)
          } END {
            if (NR != expected || length(rows) != expected) { print "GPU metrics unavailable"; exit }
            for (i = 1; i <= NR; i++) printf "%s%s", i == 1 ? "" : " | ", rows[i]
            printf "\n"
          }'
      SCRIPT
      interval     = 10
      timeout      = 5
    }
  }
}

resource "terraform_data" "gpu_binding" {
  count = local.gpu_requested ? 1 : 0
  input = local.gpu_trusted

  lifecycle {
    precondition {
      condition     = local.gpu_trusted != null && local.gpu_trusted.type_id != ""
      error_message = "The backend did not authorise a GPU type id."
    }
    precondition {
      condition     = local.gpu_trusted != null && local.gpu_trusted.count == tonumber(local.gpu_count)
      error_message = "The authorised GPU count does not match the requested count."
    }
    precondition {
      condition     = local.gpu_trusted != null && local.gpu_trusted.visible > 0 && local.gpu_trusted.nominal >= local.gpu_trusted.visible && local.gpu_trusted.nominal > 0
      error_message = "The authorised GPU memory is missing or inconsistent."
    }
    precondition {
      condition     = local.gpu_trusted != null && local.gpu_trusted.whole && !local.gpu_trusted.mixed
      error_message = "Only whole, non-mixed GPU cards may be used."
    }
    precondition {
      condition = local.gpu_trusted != null && can(local.gpu_trusted.selector["lab.example/gpu-model"]) && local.gpu_trusted.selector["lab.example/gpu-model"] != "" && alltrue([
        for key, value in local.gpu_trusted.selector : value != ""
      ])
      error_message = "The authorised GPU node selector is missing, empty or unparseable."
    }
  }
}

resource "terraform_data" "ssd_binding" {
  count = local.ssd_enabled ? 1 : 0
  input = local.ssd_claim

  lifecycle {
    precondition {
      condition     = local.ssd_ready
      error_message = "The owner's SSD space is not READY; refusing to create a workload without /work."
    }
    precondition {
      condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", local.ssd_claim))
      error_message = "The trusted SSD claim name is missing or invalid."
    }
  }
}

resource "coder_script" "workspace_startup" {
  agent_id     = coder_agent.workspace.id
  display_name = "Workspace startup"
  run_on_start = true
  script       = <<-SCRIPT
    #!/bin/sh
    set -eu
    mkdir -p /tmp/coder-bin
    cat > /tmp/coder-bin/workspace-status.py <<'WORKSPACE_STATUS'
${file("${path.module}/scripts/workspace-status.py")}
WORKSPACE_STATUS
    cat > /tmp/coder-bin/workspace-monitor.py <<'WORKSPACE_MONITOR'
${file("${path.module}/scripts/workspace-monitor.py")}
WORKSPACE_MONITOR
    chmod 0755 /tmp/coder-bin/workspace-status.py /tmp/coder-bin/workspace-monitor.py
    cat > /tmp/coder-bin/workspace-status <<'WORKSPACE_STATUS_WRAPPER'
#!/bin/sh
if [ -t 1 ]; then
  exec python3 /tmp/coder-bin/workspace-monitor.py "$@"
fi
case " $* " in
  *" --format "*) exec python3 /tmp/coder-bin/workspace-monitor.py "$@" ;;
esac
exec python3 /tmp/coder-bin/workspace-monitor.py --format json "$@"
WORKSPACE_STATUS_WRAPPER
    chmod 0755 /tmp/coder-bin/workspace-status
    python3 - "$HOME" /tmp/coder-bin <<'ENSURE_CLI_PATH' || echo 'workspace CLI PATH profile warning' >&2
${file("${path.module}/scripts/ensure_cli_path.py")}
ENSURE_CLI_PATH
    printf 'Workspace started. Home directory: %s\n' "$HOME"
  SCRIPT
}

resource "coder_script" "vscode_web" {
  count        = var.enable_vscode_web ? 1 : 0
  agent_id     = coder_agent.workspace.id
  display_name = "VS Code Web"
  run_on_start = true
  script       = <<-SCRIPT
    #!/bin/sh
    set -eu
    editor=/opt/code-server/bin/code-server
    test -x "$editor"
    umask 077
    mkdir -p /tmp/coder-code-server/data /tmp/coder-code-server/extensions
    printf 'auth: none\n' > /tmp/coder-code-server/config.yaml
    "$editor" --config /tmp/coder-code-server/config.yaml --bind-addr 127.0.0.1:13337 --auth none \
      --disable-telemetry --disable-update-check --disable-file-cache \
      --user-data-dir /tmp/coder-code-server/data \
      --extensions-dir /tmp/coder-code-server/extensions "$HOME" \
      >/tmp/coder-code-server.log 2>&1 &
    printf 'VS Code Web started. Runtime log: /tmp/coder-code-server.log\n'
  SCRIPT
}

resource "coder_script" "jupyterlab" {
  count        = local.jupyterlab_enabled ? 1 : 0
  agent_id     = coder_agent.workspace.id
  display_name = "JupyterLab"
  run_on_start = true
  script       = <<-SCRIPT
    #!/bin/sh
    set -eu
    umask 077
    export JUPYTER_RUNTIME_DIR=/tmp/jupyter-runtime
    export JUPYTER_CONFIG_DIR=/tmp/jupyter-config
    export IPYTHONDIR=/tmp/ipython
    mkdir -p "$JUPYTER_RUNTIME_DIR" "$JUPYTER_CONFIG_DIR" "$IPYTHONDIR"
    /opt/jupyterlab/bin/python -m jupyterlab --no-browser --ServerApp.ip=127.0.0.1 \
      --ServerApp.base_url="${local.jupyter_app_path}/" \
      --ServerApp.port=18888 --ServerApp.port_retries=0 --ServerApp.root_dir="$HOME" \
      --ServerApp.allow_remote_access=True --IdentityProvider.token= \
      --LabApp.extension_manager=readonly >/tmp/jupyterlab.log 2>&1 &
    printf 'JupyterLab runtime log is at /tmp/jupyterlab.log\n'
  SCRIPT
}

resource "coder_app" "jupyterlab" {
  count        = local.jupyterlab_enabled ? 1 : 0
  agent_id     = coder_agent.workspace.id
  slug         = "jupyterlab"
  display_name = "JupyterLab"
  url          = local.jupyter_app_url
  icon         = "/icon/jupyter.svg"
  subdomain    = var.jupyter_subdomain
  share        = "owner"

  healthcheck {
    # The healthcheck runs inside the workspace, so it must include the same
    # base path Jupyter serves (the root /api/status returns 404).
    url       = "${local.jupyter_app_url}/api/status"
    interval  = 5
    threshold = 12
  }
}

resource "coder_app" "vscode_web" {
  count        = var.enable_vscode_web ? 1 : 0
  agent_id     = coder_agent.workspace.id
  slug         = "code-server"
  display_name = "VS Code Web"
  url          = "http://127.0.0.1:13337/?folder=${local.home_path}"
  icon         = "/icon/code.svg"
  subdomain    = false
  share        = "owner"

  healthcheck {
    url       = "http://127.0.0.1:13337/healthz"
    interval  = 3
    threshold = 10
  }
}

# ---------------------------------------------------------------------------
# Lab policy gate.
#
# Every managed workload in this template depends on this gate, so a refused
# build cannot create a Pod. The helper reads its URL and provisioner token from
# the provisioner environment; neither is a Terraform variable, query value or
# output, and the workspace never sees the token.
#
# Start/create/update/restart must pass the gate. Stop and delete do not call
# the Lab API: releasing capacity is the runtime's job, driven by observations.
# ---------------------------------------------------------------------------
locals {
  environment      = length(var.image_catalog) > 0 ? coalesce(try(one(data.coder_parameter.environment[*].value), null), var.default_environment) : ""
  workspace_image  = length(var.image_catalog) > 0 ? lookup(var.image_catalog, local.environment, "") : var.workspace_image
  gate_transitions = ["start", "create", "update", "restart"]
  # A template import runs a simulated start plan with no workspace or owner
  # identity. That is not a user build: only a real build has both ids.
  # Coder's provisioner sets CODER_WORKSPACE_BUILD_ID only for a real build; a
  # template import plan has an empty value. The provider fabricates placeholder
  # ids/names during import, so the build identity is the only trustworthy
  # signal available to the template.
  has_build_identity = try(data.external.build_context.result.build_id, "") != ""
  template_preview   = (data.coder_workspace.current.transition == "" || data.coder_workspace.current.transition == null) || !local.has_build_identity
  gate_enabled       = contains(local.gate_transitions, data.coder_workspace.current.transition) && local.has_build_identity
  # Coder v2.38.7 path apps strip the /@.../apps/<slug> prefix before forwarding
  # (coderd/workspaceapps/proxy.go sets r.URL.Path = chiPath). The app upstream
  # URL therefore has to carry the same prefix that Jupyter uses as its
  # base_url, so the joined path still matches. A subdomain app needs the root.
  # Trusted GPU binding, only from the protected helper response. gpu_count is
  # the member's requested card count; the type, selector, memory and whole-card
  # facts come from the backend, never from template parameters.
  gpu_requested = local.gate_enabled && tonumber(local.gpu_count) > 0
  gpu_trusted = local.gpu_requested ? {
    type_id  = try(data.external.lab_policy_admit[0].result.gpu_type_id, "")
    count    = try(tonumber(data.external.lab_policy_admit[0].result.gpu_count), 0)
    selector = try(jsondecode(data.external.lab_policy_admit[0].result.gpu_node_selector_json), {})
    visible  = try(tonumber(data.external.lab_policy_admit[0].result.gpu_visible_memory_bytes), 0)
    nominal  = try(tonumber(data.external.lab_policy_admit[0].result.gpu_nominal_memory_bytes), 0)
    whole    = try(data.external.lab_policy_admit[0].result.gpu_whole_card, "") == "true"
    mixed    = try(data.external.lab_policy_admit[0].result.gpu_mixed_card_node, "") == "true"
  } : null
  gpu_selector = local.gpu_trusted == null ? {} : local.gpu_trusted.selector
  # SSD is mounted only when this template version is enabled AND the gate
  # admitted the build. The claim comes from the protected helper response, not
  # from a member parameter.
  ssd_enabled = var.enable_ssd && local.gate_enabled
  ssd_claim   = local.ssd_enabled ? try(data.external.lab_policy_admit[0].result.ssd_claim, "") : ""
  ssd_ready   = local.ssd_enabled && try(data.external.lab_policy_admit[0].result.ssd_ready, "") == "true"
  # Environment-aware capability: catalog environments require an explicit
  # admin entry; only the legacy no-catalog path falls back to the old toggle.
  jupyterlab_enabled = length(var.image_catalog) > 0 ? try(var.environment_jupyterlab[local.environment], false) : var.enable_jupyterlab
  jupyter_app_path   = var.jupyter_subdomain ? "" : "/@${local.username}/${data.coder_workspace.current.name}.workspace/apps/jupyterlab"
  jupyter_app_url    = "http://127.0.0.1:18888${local.jupyter_app_path}"
}

resource "terraform_data" "gpu_parameter_guard" {
  input = local.gpu_count == "0" ? "cpu" : data.coder_parameter.gpu_type_id.value
  lifecycle {
    precondition {
      condition     = data.coder_workspace.current.transition != "start" || local.gpu_count == "0" || (can(tonumber(local.gpu_count)) && tonumber(local.gpu_count) >= 1 && tonumber(local.gpu_count) <= var.available_gpu_count && contains(var.approved_gpu_type_ids, data.coder_parameter.gpu_type_id.value))
      error_message = "The selected GPU type/count is not approved for this template tier."
    }
  }
}

resource "terraform_data" "pilot_owner_guard" {
  input = data.coder_workspace_owner.current.id
  lifecycle {
    precondition {
      condition = !local.has_build_identity || data.coder_workspace.current.transition != "start" || (
        var.template_enabled && (local.gpu_count == "0" || !var.pilot_owner_only || contains(var.pilot_owner_ids, data.coder_workspace_owner.current.id))
      )
      error_message = "This T4 template requires the Coder account to be on the approved owner list."
    }
  }
}

resource "terraform_data" "gpu_environment_guard" {
  input = local.gpu_count == "0" ? "cpu" : format("%s:%s", local.environment, data.coder_parameter.gpu_type_id.value)
  lifecycle {
    precondition {
      condition     = data.coder_workspace.current.transition != "start" || local.gpu_count == "0" || contains(lookup(var.environment_gpu_models, local.environment, []), data.coder_parameter.gpu_type_id.value)
      error_message = "The selected image environment is not registered as compatible with the selected GPU model."
    }
  }
}

data "external" "lab_policy_admit" {
  count      = local.gate_enabled ? 1 : 0
  depends_on = [terraform_data.gpu_parameter_guard, terraform_data.gpu_environment_guard, terraform_data.pilot_owner_guard]
  program    = [var.lab_policy_helper]

  query = {
    owner_id       = data.coder_workspace_owner.current.id
    template_id    = data.coder_workspace.current.template_id
    workspace_name = data.coder_workspace.current.name
    transition     = data.coder_workspace.current.transition
  }
}

resource "terraform_data" "lab_policy_gate" {
  count = local.gate_enabled ? 1 : 0
  input = data.external.lab_policy_admit[0].result

  lifecycle {
    precondition {
      condition     = data.external.lab_policy_admit[0].result.allow == "true"
      error_message = "Lab policy did not admit this workspace build."
    }
    precondition {
      # The helper must return the trusted identity; a partial answer is a
      # refusal, not a default.
      condition = alltrue([
        for key in ["namespace", "home_claim", "home_volume", "uid", "gid", "build_id", "reservation_id", "spec_revision"] :
        can(data.external.lab_policy_admit[0].result[key]) && data.external.lab_policy_admit[0].result[key] != ""
      ])
      error_message = "Lab policy returned an incomplete admission result."
    }
  }
}

locals {
  positive_decimal = "[1-9][0-9]*([.][0-9]{1,3})?|0[.]([1-9][0-9]{0,2}|0[1-9][0-9]?|00[1-9])"
  # The import plan has no owner identity; use a fixed preview name so the
  # reviewable shape can be planned, never applied (the namespace and ids are
  # placeholders and the gate is skipped only in this preview context).
  username      = local.template_preview ? "template-preview" : data.coder_workspace_owner.current.name
  home_path     = "/home/${local.username}"
  personal_home = lookup(var.personal_homes, data.coder_workspace_owner.current.id, null)
  gate          = local.gate_enabled ? data.external.lab_policy_admit[0].result : null

  # Trusted identity comes from the gate (the Lab API's Home registration), not
  # from a hand-maintained map. The map is only kept as a legacy cross-check.
  home_claim     = local.template_preview ? "coder-template-preview-only" : try(local.gate.home_claim, null)
  posix_id       = local.template_preview ? 10000 : try(tonumber(local.gate.uid), null)
  posix_gid      = local.template_preview ? 10000 : try(tonumber(local.gate.gid), null)
  home_volume    = local.template_preview ? "coder-template-preview-only" : try(local.gate.home_volume, null)
  build_id       = local.template_preview ? "00000000-0000-4000-8000-000000000000" : try(local.gate.build_id, "")
  reservation_id = local.template_preview ? "00000000-0000-4000-8000-000000000000" : try(local.gate.reservation_id, "")
  spec_revision  = local.template_preview ? "1" : try(local.gate.spec_revision, "")
  # Scratch is intentionally absent from the new-template UI and is always 0.
  # Existing e443 builds with scratch_gib=0 remain compatible; a non-zero old
  # build remains fail-closed under the old guard/Policy, never silently enabled.
  scratch_gib    = 0
  scratch_mib    = 0
  public_claims  = local.template_preview ? [] : lookup(var.public_volume_claims, data.coder_workspace_owner.current.id, [])
  gpu_count      = data.coder_parameter.gpu_count.value
  compute_nodes  = setunion([var.compute_node], var.alternate_compute_nodes)
  workspace_name = local.template_preview ? "template-preview" : "coder-${data.coder_workspace.current.id}"

  # The workspace namespace is a server-side record. There is no fallback to a
  # shared namespace: a missing binding fails the plan instead.
  namespace = local.template_preview ? "coder-preview" : try(local.gate.namespace, "")

  owner_label = local.template_preview ? "template-preview" : data.coder_workspace_owner.current.id
  pool        = local.gpu_count == "0" ? "cpu" : var.gpu_pool

  # There is deliberately no tier-only GPU precheck here: a user whose base
  # tier is basic can still be allowed by an approved grant. The trusted
  # binding plus the effective allowance in admission decide that, and this
  # form must not pre-empt it.

  labels = {
    app       = "coder-workspace"
    workspace = data.coder_workspace.current.id
  }
  pod_labels = merge(local.labels, {
    "lab.example/coder-owner"  = local.owner_label
    "lab.example/owner-id"     = local.owner_label
    "lab.example/workspace-id" = local.template_preview ? "template-preview" : data.coder_workspace.current.id
    # The runtime observer selects pods by this label. Without it the observer
    # cannot see workspace pods at all and the ledger never commits.
    "lab.example/managed-by"     = "lab-runtime"
    "lab.example/build-id"       = local.build_id
    "lab.example/reservation-id" = local.reservation_id
    "lab.example/spec-revision"  = local.spec_revision
  })

  compute = merge({
    cpu    = data.coder_parameter.cpu.value
    memory = "${trimsuffix(data.coder_parameter.memory.value, "Gi")}Gi"
  }, local.gpu_count == "0" ? {} : { "nvidia.com/gpu" = local.gpu_count })

  # CPU-only workspaces run on the T4 workers too: they take CPU and memory
  # from the same nodes and simply request no GPU. They must not carry a pool
  # selector or a GPU taint toleration, otherwise the shared capacity would be
  # unreachable. Only a GPU workspace pins its pool.
  pool_node_selector = var.pool_label_key == "" || local.gpu_count == "0" ? {} : { (var.pool_label_key) = local.pool }

  pool_tolerations = var.gpu_pool_taint_key == "" || local.gpu_count == "0" ? [] : [{
    key      = var.gpu_pool_taint_key
    operator = "Equal"
    value    = local.pool
    effect   = "NoSchedule"
  }]
}

resource "kubernetes_service_v1" "workspace" {
  count = data.coder_workspace.current.start_count
  # The SSD readiness guard is evaluated before the workload too; with
  # enable_ssd=false it has count 0 and the edge is inert.
  depends_on = [terraform_data.lab_policy_gate, terraform_data.ssd_binding]

  metadata {
    name      = local.workspace_name
    namespace = local.namespace
    labels    = local.labels
  }
  spec {
    cluster_ip = "None"
    selector   = local.labels
    port {
      name        = "rendezvous"
      port        = 29500
      target_port = "29500"
    }
  }
}

resource "kubernetes_deployment_v1" "workspace" {
  count = data.coder_workspace.current.start_count
  # The SSD readiness guard is evaluated before the workload too; with
  # enable_ssd=false it has count 0 and the edge is inert.
  depends_on = [terraform_data.lab_policy_gate, terraform_data.ssd_binding]

  lifecycle {
    precondition {
      condition     = length(var.image_catalog) == 0 || contains(keys(var.image_catalog), local.environment)
      error_message = "The selected environment version is not in the approved catalog."
    }
    precondition {
      condition     = length(var.image_catalog) == 0 || can(regex("@sha256:[0-9a-f]{64}$", local.workspace_image))
      error_message = "The approved environment image must be digest-pinned."
    }
    precondition {
      condition     = local.template_preview || (local.namespace != "" && local.home_claim != null && local.posix_id != null)
      error_message = "Lab policy did not return a usable namespace and home identity for this build."
    }
    precondition {
      # Legacy map, when present, must agree with the trusted result.
      condition = local.template_preview || local.personal_home == null || (
        local.personal_home.namespace == local.namespace && local.personal_home.claim == local.home_claim
      )
      error_message = "The legacy personal_homes entry disagrees with the trusted home registration."
    }
    precondition {
      condition     = local.template_preview || local.namespace != ""
      error_message = "Your account has no namespace binding yet. Ask a lab administrator to finish provisioning."
    }
    precondition {
      condition     = local.template_preview || can(regex("^[A-Za-z0-9][A-Za-z0-9-]*$", local.username))
      error_message = "The Coder username cannot be used as a home directory."
    }
  }

  metadata {
    name      = local.workspace_name
    namespace = local.namespace
    labels    = local.labels
  }
  spec {
    replicas = 1
    selector {
      match_labels = local.labels
    }
    strategy {
      type = "Recreate"
    }
    template {
      metadata {
        labels = local.pod_labels
      }
      spec {
        automount_service_account_token = false
        dynamic "volume" {
          for_each = local.ssd_enabled ? [1] : []
          content {
            name = "ssd"
            persistent_volume_claim {
              claim_name = local.ssd_claim
              read_only  = false
            }
          }
        }
        runtime_class_name = local.gpu_count == "0" ? null : var.gpu_runtime_class
        node_selector = merge({
          "kubernetes.io/arch" = "amd64"
          "lab.example/role"   = "compute"
        }, local.gpu_count == "0" ? {} : local.gpu_selector, local.pool_node_selector)
        dynamic "toleration" {
          for_each = local.pool_tolerations
          content {
            key      = toleration.value.key
            operator = toleration.value.operator
            value    = toleration.value.value
            effect   = toleration.value.effect
          }
        }
        # The provider's init script builds both the download and the agent
        # registration URL from the provisioner's Coder URL, which is the public
        # origin. Resolve that exact hostname to the host gateway inside the pod
        # (no wildcard, no template parameter visible to members) and trust the
        # candidate CA through the mounted bundle.
        dynamic "host_aliases" {
          for_each = [1]
          content {
            ip        = var.coder_public_gateway_ip
            hostnames = [var.coder_access_host]
          }
        }
        affinity {
          node_affinity {
            required_during_scheduling_ignored_during_execution {
              node_selector_term {
                match_expressions {
                  key      = "kubernetes.io/hostname"
                  operator = "In"
                  values   = data.coder_parameter.host.value == "auto" ? sort(tolist(local.compute_nodes)) : [data.coder_parameter.host.value]
                }
                # The compute-role nodeSelector plus this hostname allowlist
                # already exclude the control plane; repeating it as DoesNotExist
                # expressions trips the static admission rules.
              }
            }
          }
        }
        security_context {
          run_as_non_root = true
          run_as_user     = local.posix_id
          run_as_group    = local.posix_gid
          fs_group        = local.posix_gid
          seccomp_profile {
            type = "RuntimeDefault"
          }
        }
        container {
          name              = "dev"
          image             = local.workspace_image
          image_pull_policy = "IfNotPresent"
          working_dir       = local.home_path
          dynamic "volume_mount" {
            for_each = local.ssd_enabled ? [1] : []
            content {
              name       = "ssd"
              mount_path = "/work"
              read_only  = false
            }
          }
          # Tooling identity comes only from the official workspace data source;
          # there is no member-fillable parameter with this name.
          env {
            name  = "LAB_WORKSPACE_ID"
            value = data.coder_workspace.current.id
          }
          env {
            name  = "CODER_OWNER_ID"
            value = data.coder_workspace_owner.current.id
          }
          env {
            name  = "CODER_WORKSPACE_ID"
            value = data.coder_workspace.current.id
          }
          env {
            name  = "EXPECTED_GPUS"
            value = local.gpu_count
          }
          env {
            name  = "WORKSPACE_HOME_VOLUME"
            value = local.home_volume == null ? "" : local.home_volume
          }
          env {
            name = "POD_NAME"
            value_from {
              field_ref { field_path = "metadata.name" }
            }
          }

          command = ["/usr/bin/tini", "-g", "--", "/bin/sh", "-ec", <<-SCRIPT
            if [ -f /etc/coder-ca/ca.pem ]; then
              cat /etc/ssl/certs/ca-certificates.crt /etc/coder-ca/ca.pem > /tmp/coder-ca-bundle.pem
            else
              cp /etc/ssl/certs/ca-certificates.crt /tmp/coder-ca-bundle.pem
            fi
            uid="$(id -u)"
            gid="$(id -g)"
            awk -F: -v name="$USER" -v id="$uid" '$1 != name && $3 != id' /etc/passwd > /tmp/coder-passwd
            awk -F: -v name="$USER" -v id="$gid" '$1 != name && $3 != id' /etc/group > /tmp/coder-group
            printf '%s:x:%s:%s:Coder workspace:%s:/bin/bash\n' "$USER" "$uid" "$gid" "$HOME" >> /tmp/coder-passwd
            printf '%s:x:%s:\n' "$USER" "$gid" >> /tmp/coder-group
            export LD_PRELOAD=/usr/local/lib/libnss_wrapper.so
            export NSS_WRAPPER_PASSWD=/tmp/coder-passwd NSS_WRAPPER_GROUP=/tmp/coder-group
            LAB_HOME="$HOME"; export LAB_HOME
            export PATH="/tmp/coder-bin:$PATH"
            ${file("${path.module}/scripts/ensure-dev.sh")}
            ${coder_agent.workspace.init_script}
          SCRIPT
          ]
          security_context {
            run_as_non_root            = true
            read_only_root_filesystem  = true
            allow_privilege_escalation = false
            capabilities {
              drop = ["ALL"]
            }
          }
          env {
            name  = "CODER_AGENT_TOKEN"
            value = coder_agent.workspace.token
          }
          env {
            name  = "HOME"
            value = local.home_path
          }
          env {
            name  = "USER"
            value = local.username
          }
          env {
            name  = "LOGNAME"
            value = local.username
          }
          env {
            name = "WORKSPACE_NODE_NAME"
            value_from {
              field_ref {
                field_path = "spec.nodeName"
              }
            }
          }
          env {
            name  = "WORKSPACE_DNS_NAME"
            value = "${local.workspace_name}.${local.namespace}.svc.cluster.local"
          }
          env {
            name  = "SSL_CERT_FILE"
            value = "/tmp/coder-ca-bundle.pem"
          }
          env {
            name  = "CURL_CA_BUNDLE"
            value = "/tmp/coder-ca-bundle.pem"
          }
          env {
            name  = "SHELL"
            value = "/bin/bash"
          }
          env {
            name  = "NVIDIA_DRIVER_CAPABILITIES"
            value = "compute,utility"
          }
          resources {
            requests = merge(local.compute, { "ephemeral-storage" = "128Mi" })
            limits   = merge(local.compute, { "ephemeral-storage" = "1Gi" })
          }
          volume_mount {
            name       = "home"
            mount_path = local.home_path
          }
          dynamic "volume_mount" {
            for_each = local.home_path == "/home/dev" ? [] : [1]
            content {
              name       = "home"
              mount_path = "/home/dev"
            }
          }
          volume_mount {
            name       = "tmp"
            mount_path = "/tmp"
          }
          dynamic "volume_mount" {
            for_each = var.coder_ca_config_map == "" ? [] : [1]
            content {
              name       = "coder-ca"
              mount_path = "/etc/coder-ca"
              read_only  = true
            }
          }
          dynamic "volume_mount" {
            for_each = toset(local.public_claims)
            content {
              name       = volume_mount.value
              mount_path = "/${volume_mount.value}"
              read_only  = true
            }
          }
        }
        volume {
          name = "home"
          persistent_volume_claim {
            claim_name = local.home_claim
          }
        }
        volume {
          name = "tmp"
          empty_dir {
            size_limit = "512Mi"
          }
        }
        dynamic "volume" {
          for_each = var.coder_ca_config_map == "" ? [] : [1]
          content {
            name = "coder-ca"
            config_map {
              name = var.coder_ca_config_map
            }
          }
        }
        dynamic "volume" {
          for_each = toset(local.public_claims)
          content {
            name = volume.value
            persistent_volume_claim {
              claim_name = volume.value
              read_only  = true
            }
          }
        }
      }
    }
  }
}
