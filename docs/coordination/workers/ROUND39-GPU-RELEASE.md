# 多卡开放准备 · Worker 提示词

W2、W3 同时发。两份交付由统筹审查和合流，发出明确的验收提交后再给 W5。当前中央参考版本 `4a3947d`。复用各自工作树、隔离测试库、现有镜像与 provider 缓存。本轮 worker 使用本机隔离测试，现场发布由统筹安排。

## W2 · 修正等级授权与 Runtime 配额

沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`。现网试点用账号标准 GPU 硬上限 4、等级授权 3，Policy 正确拒绝第四张，但 Kubernetes `ResourceQuota` 被投影成 7。证据在中央 `target/prepare-r39g-pilot.Wyixks/evidence/quota-projection-observed.json`，实卡和回收结果见 `docs/reports/COORDINATOR-R39G-LIVE.md`。

检查 `services/lab-policy/internal/store/runtime_ops.go` 的 `DesiredStateSnapshot` 和 `runtime.go` 的 `Decide` 中叠加授权额度的路径。`gpu_scope=tier` 提供该池的使用许可及累计张数上限，账号硬上限从 `budgets` 读取。上述例子期望 Runtime 投影标准 GPU 上限为 4，批准范围内的 2+1 继续可用，第四张继续按等级授权拒绝。保留旧型号及历史授权的现有预算语义、两个等级各自计数、主流程的预留和停止回收。

使用隔离 PostgreSQL 对照真实 Policy 接口。覆盖 4+3 的投影应为 4、标准与高级分开、旧型号授权兼容、2+1 与第四张拒绝、停止后用量归零。对照现有 Runtime 读取的配额字段，确认两个方向采用同一预算语义。交产品提交、运行命令、实测响应和 `docs/reports/W2-R39-RELEASE.md`。

## W3 · 准备原标准 GPU 模板的正式双卡版本

沿用 `/home/jay1an/coder/worktrees/w3-round6-joint`。现网 `lab-gpu-t4` 默认版本只支持一张，R39G 现场用原模板下的非默认版本完成了实卡 2+1。工作目录为 `deploy/candidate-artifacts/r39-gpu-access`。保留按账号白名单隔离的试点配置，并准备供正式发布的 profile。它沿用 `lab-gpu-t4` 的 slug，给出 `0/1/2` 选项，继续用现有 GPU 镜像和节点型号选择。正式 profile 的身份、GPU 型号、卡数和权限取可信 Coder/Policy 构建输入及准入结果，适用于所有获批成员。用户表单继续只提供规格选择。

正式 profile 的 GPU 启动须在创建 Pod 前取得完整的服务端准入结果。用 Terraform 测试验证已授权的一张和两张、账号无授权、预算不足、服务端拒绝、输入不完整以及旧工作区的停止和回收。在输出物中提供 `max_gpu_cards=2` 的环境登记信息，以及原活跃版本、环境映射的快照和回退所需字段。打包时提供 Coder 可解包的目录条目。现场 `r39g-t4-two-pilot` 第一次导入曾因目录条目缺失失败，参考 `docs/reports/COORDINATOR-R39G-PILOT.md`。交产品提交、Terraform fmt/validate/目标测试和 `docs/reports/W3-R39-RELEASE.md`。

## W5 · 现在可发

沿用已有验收工作树，固定中央提交 `0ef48c89fdff3883b6f3a52fdab9d7891036182d`。这一提交已含 W2 配额修订、W3 正式 profile 和统筹回退与负例校准。复用隔离 PostgreSQL、实际 Policy HTTP 和 Terraform 缓存。

- 从 Policy 实际响应到 Runtime 的 `ResourceQuota` 渲染，复测账号上限 4、授权 3 时投影 4，已获批的 2+1 可用，第 4 张拒绝，停止回收归零。旧型号权限兼容，两个 GPU 等级分开。
- 使用 `deploy/candidate-artifacts/r39-gpu-access/profiles/lab-gpu-t4-release.tfvars` 及其实际归档。确认发布复用现有 `lab-gpu-t4`，目录登记 `max_gpu_cards=2`，有授权可选 1/2 张。无授权、额度不足、服务端拒绝、返回有效 JSON 但缺 Home 标识均在准备工作负载前失败。执行 `sh tests/test_release_negatives.sh` 核对对应错误，复测已存在工作区的停止路径。
- 核对正式 profile 归档目录和环境映射。回退按统筹保存的当前线上版本及环境快照，当前是单卡。中央 `target/review-r39-coordinator/r39-release-archive-path.txt` 指向实测归档，`r39-release-rollback-readback.json` 保存基线。

交 `docs/reports/W5-R39-RELEASE.md`，写明固定提交、命令和结果。复用 [已有实卡及 NCCL 证据](../../reports/COORDINATOR-R39G-LIVE.md)，现场更新及默认版本切换由统筹执行。
