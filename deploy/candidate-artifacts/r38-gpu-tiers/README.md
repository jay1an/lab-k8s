# R38 CPU / standard GPU / premium GPU templates

Baseline: central `6d3b588`. Reuses the current workspace module and the
verified cached GPU image `lab.local/gpu-dev@sha256:c6520313...`.

| Template | Profile | GPU pool | Approved model IDs | GPU card |
|---|---|---|---|---|
| `lab-cpu-small` | `profiles/cpu-small-r38.tfvars` | none | none | 0 |
| `lab-gpu-t4` (standard) | `profiles/lab-gpu-standard-r38.tfvars` | `gpu-standard` | `tesla-t4-16gb` | 1 |
| `lab-gpu-premium` | `profiles/lab-gpu-premium-r38.tfvars` | `gpu-premium` | `rtx-4090-24gb` placeholder; no registered devices | currently unavailable |

GPU tiers share one `main.tf`. `approved_gpu_type_ids` and
`environment_gpu_models` are trusted admin inputs; the member selects only an
approved model and compatible environment. `gpu_type_id` is a non-mutable Coder
parameter; `gpu_parameter_guard` and `gpu_environment_guard` fail before the
Policy helper. GPU model/selector/memory/count still come from Policy. The
independent `lab-nvidia-workspace` RuntimeClass is used; CPU and zero-card
builds use `runtimeClassName=null`.

`pilot_owner_ids` remains the administrator-supplied R37 test-account allowlist
and permits stop/delete cleanup. `public_volume_claims` is admin-controlled and
empty until W2 supplies approved owners.


## W2 R38 参数样例与导入映射

W2 handoff：`58f0108`（`contracts/r38/HANDOFF-W2-R38.md`）。W3 模板实际参数名为
`environment`、`cpu`、`memory`、`gpu_count`、`gpu_type_id`；W2 的 `gpu_tier` 不新增
Coder 参数，由申请/审批决定等级，模板 profile 决定 `gpu_pool`。

| 模板 slug | tier | pool | gpu_type_id | environment key / Coder 值 | 镜像引用 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| `lab-cpu-small` | CPU | 无 | 无 | CPU 目录版本 | 现有 CPU 镜像 | 既有策略 |
| `lab-gpu-t4` | standard | `gpu-standard` | `tesla-t4-16gb` | `gpu-t4-pytorch-r33` / `gpu-t4-pytorch-r33` | `lab.local/gpu-dev@sha256:c652...` | 实机已验证 |
| `lab-gpu-premium` | premium | `gpu-premium` | 未登记 | 无批准 GPU 环境 | 占位 | `template_enabled=false` |

W2 的 environment **version UUID** 尚未在 handoff 中给出具体值；W3 的
`image_catalog` 只接受 key 和 digest 固定镜像，版本 UUID 由 W2/发布窗口回填，
不把 UUID 当作镜像地址。标准同池第二个型号仅为测试 fixture，不进入正式 profile。

导入方式（操作员在 Coder 2.38.7 执行）：

```sh
tar -xzf dist/lab-gpu-t4.tar.gz -C /tmp/lab-gpu-t4
coder templates create lab-gpu-t4 --directory /tmp/lab-gpu-t4 --variable-file /tmp/lab-gpu-t4/pilot.tfvars
```

每个归档的顶层 `pilot.tfvars` 是该模板的生效 profile；`profiles/` 仅保留来源副本。
更新用 `coder templates versions create lab-gpu-t4 --directory ... --variable-file ...`。
Coder 预填支持 URL 查询参数（如
`/templates/lab-gpu-t4/workspace?param.gpu_type_id=tesla-t4-16gb&param.environment=gpu-t4-pytorch-r33&param.gpu_count=1&param.cpu=1&param.memory=2`）；
实际字段以模板版本导入后的参数元数据为准。参考
[Coder parameters 文档](https://coder.com/docs/templates/extending-templates/parameters/#create-autofill)。

## Verify/build

```sh
cd deploy/candidate-artifacts/r38-gpu-tiers
terraform init -backend=false
terraform test -filter=tests/lab_gpu_tiers.tftest.hcl
sh tests/test_gpu_pool_labels.sh
python3 tests/test_build_package.py
python3 build_packages.py
```

The Terraform cases cover an approved standard-tier choice among two synthetic
models, wrong model, wrong environment, unlisted owner and the CPU branch.
No-grant and capacity are Policy/helper checks; final W2 mappings and real
premium hardware remain a joint release dependency.

RuntimeClass/node label files are under `cluster/`; apply only from the
operator terminal.

## R39D 容量来源（W4）

`tiers.json` 是 W3 给 W4 的受控模板容量来源：每个 slug 的
`gpu_count_options`、`max_gpu_cards`、pool、批准型号和 profile/archive 都在此列出。
Coder 表单选项由 profile 的 `available_gpu_count` 生成；W4 只展示实际有效的模板
选项，不能按池总量推算单 Pod 上限。

- 现网 T4 标准 profile：0/1；
- R39 多卡 profile：0/1/2（在 `r39-gpu-access`）；
- `lab-gpu-standard-future4`：0..4，标记 `simulated:true`，仅用于未来单节点四卡的
  离线正例，不代表现网容量；
- 高级 profile：0 且关闭。

同一型号两台节点可分别容纳两个单卡工作区，但一个 2 卡 Pod 不能由两台各一张拼成；
多卡 Pod 只有一个 `nvidia.com/gpu` 请求和一个型号 selector。
