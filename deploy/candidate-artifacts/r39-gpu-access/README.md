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

## R39 多卡和单节点放置

标准 profile `profiles/lab-gpu-standard-r39.tfvars` 设置
`available_gpu_count=2`；Coder 参数 `gpu_count` 只提供 0/1/2，`gpu_type_id` 仍是
批准型号。`gpu_parameter_guard` 校验数量不超过模板声明的可用上限；真正的 Grant
数量、池型号和账号 CPU/RAM 仍由 Policy helper 校验。

| Coder 参数 | 值 | 来源 |
| --- | --- | --- |
| `cpu` | 账号余量内 | 成员填写 |
| `memory` | 账号余量内 | 成员填写 |
| `environment` | `gpu-t4-pytorch-r33` | 可信目录 |
| `gpu_count` | `0`/`1`/`2` | 成员选择；Policy 再校验 |
| `gpu_type_id` | `tesla-t4-16gb` | 管理员批准 |
| `host` | 固定计算节点 | 模板 |

多卡不拆成多个 Pod/卷：一个 Pod 只有一个 `nvidia.com/gpu: "2"` 请求和一个型号
`nodeSelector`，因此 Kubernetes 必须把两张卡放在同一节点；池里两台各一张空闲不能
满足这个 Pod。单卡 profile（`lab-gpu-standard` R38）保持原样。

### 验证

```sh
cd deploy/candidate-artifacts/r39-gpu-access
terraform init -backend=false
terraform test -filter=tests/lab_gpu_multi.tftest.hcl
python3 tests/test_build_packages.py
```

R39 测试：1 卡；2 卡同一 Pod、同一 `lab.example/gpu-model` selector、无逐卡卷；3 卡
在模板 guard 被拒。W2 的两张授权和“同节点只剩一张空闲”的真实调度仍需联合窗口
（Kubernetes 会让两张请求 Pending，不能由池总量伪造）。

W2 R39 接口未交付时，本包只用合成 helper 覆盖模板字段；W2 交付后把对应 tier
数量/账本结果接入，不改 Coder 参数名。

## W2 R39 实际接线字段

W2 handoff `32eb6fd`（`contracts/r39/HANDOFF-W2-R39.md`）：

```json
{"pool":"gpu-standard","gpu_tier":"standard","gpu_count":2,
 "duration_seconds":3600,"reason":"two T4"}
```

- 申请 `gpu_count` 默认 1，W3 模板参数同名同值，不需要新参数；
- 审批可批准 1 或 2 张，Grant 的 live-card 校验决定能否同时在两个工作区各 1 张或
  同一工作区 2 张；第三张在 Policy 拒绝；
- 旧请求省略 `gpu_count` 仍按 1 张；旧按型号 Grant 保持原范围；
- W3 的 `gpu_parameter_guard` 只做模板最大 2 张和批准型号的前置校验，W2 仍负责
  Grant、CPU/RAM 和实际卡数。R39 profile 设置 `available_gpu_count=2`，R38 单卡
  profile 不动。

## R39 正式发布 profile

`profiles/lab-gpu-t4-release.tfvars` 使用 slug `lab-gpu-t4`，对所有 Policy 批准成员
开放，`pilot_owner_only=false`，GPU 选项 0/1/2，仍使用 `lab-nvidia-workspace`、
`gpu-t4-pytorch-r33`、T4 镜像和型号 selector。`pilot_owner_ids` 继续仅用于试点
profile `lab-gpu-standard-r39.tfvars`。

`release/lab-gpu-t4-release.json` 记录 `max_gpu_cards=2`、环境 key/镜像/待回填
version UUID、活动版本和回退 profile。正式发布前必须回填 Coder template/version UUID
和 W2 环境 version UUID；回退使用 R39 pilot profile 和上一个 Coder 版本。

Terraform 目标：

```sh
terraform test -filter=tests/lab_gpu_release.tftest.hcl       # 1/2 卡、CPU
sh tests/test_release_negatives.sh                           # 无授权/预算/服务端拒绝/不完整
```

负例使用 `command=apply`，因为外部 helper 的 `allow=false` 在 plan 阶段可能是未知值；
四个目标都应在创建 Pod 前失败。正式 profile 的拒绝门是
`terraform_data.lab_policy_gate` 的完整身份/allow 检查，后接 `gpu_binding` 的受信
型号/数量/整卡检查。

## 包目录条目

`build_packages.py` 为每个 tar 显式写入 `.` 根目录和各子目录条目，避免 Coder
解包时缺目录。`tests/test_build_packages.py` 同时核对每个归档的顶层 profile、
所需目录和文件，以及无旧 `dist/`。
