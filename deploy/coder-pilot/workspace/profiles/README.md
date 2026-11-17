# 复用旧模板与缓存镜像（R13）

## 来源

| 来源 | 内容 |
| --- | --- |
| `snapshot-2026-11-13/templates/` | 10 份 `source.tar`（POSIX tar，非 gzip）+ `variables.json` + `version.json`，原件保留 |
| `r13-observed-state.json` | 两节点 cache 与三份 `confirmed_legacy_template_profiles` |
| `deploy/coder-pilot/workspace/main.tf` | 当前受控模板基础（Policy gate、官方 Agent、code-server/JupyterLab、可信 Home）；**优先在它上适配** |

复用的旧模板：`lab-jupyterlab`（`browser-notebook-v3`）、`lab-vscode-web-pilot`
（`same-owner-network-v1`）、`lab-cpu-custom-pilot`。它们的 `main.tf` 是当前模板的前身，
启动脚本/应用定义已合并进当前 `main.tf`，不再单独安装旧版本。

## 已核验镜像（两节点 cache）

| 用途 | 镜像 | 可用工具（依据 tag/清单，未启动容器核实） |
| --- | --- | --- |
| CPU + VS Code Web | `lab.local/workspace-cpu-vscode-web@sha256:8b4e536d…04bab` | code-server 4.145.2、git |
| JupyterLab | `lab.local/workspace-jupyterlab@sha256:78d108b3…d092` | JupyterLab（模板脚本启动） |
| CPU 基础 | `lab.local/workspace-cpu@sha256:af8a5a4c…5b4` | 基础 shell/git |
| CUDA base | `docker.io/nvidia/cuda:12.8.1-base-ubuntu24.04` | **仅 CUDA base，不是带 IDE 的工作区镜像** |

两个 `cache digest` 不是同一含义：`workspace-cpu-vscode-web` 的另一个摘要
`a611c123…` 是另一层/版本，不能当作同一镜像互换。

## 使用

模板变量在创建版本时传入：

```sh
terraform -chdir=deploy/coder-pilot/workspace plan -var-file=deploy/coder-pilot/workspace/profiles/cpu-small.tfvars
```

CPU 最小规格：2 vCPU / 4 GiB / 0 GPU（由模板参数 `cpu`/`memory`/`gpu_count` 的成员输入给出，
`gpu_count` 默认 0）。Scratch 关闭（`scratch_storage_class = ""`），不挂公共卷。

## 阻塞

- `lab.local/*` 镜像未导入时不能启动；本机只核对了 cache 记录，未做镜像导入。
- code-server 版本/工具清单来自镜像 tag 与模板脚本，未在真实 Pod 内执行 `code-server --version`。
