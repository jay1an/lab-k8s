# R39 · 正式双卡发布准备

后续见 [正式发布验收](COORDINATOR-R39-RELEASE-LIVE.md)。

2026-12-07。W5 已验收固定候选 `0ef48c89fdff3883b6f3a52fdab9d7891036182d`，覆盖配额、正式模板归档、正例与拒绝。统筹补测隔离 Policy 的实际 `desired-state` HTTP 响应，再用现有 Runtime 代码生成 `ResourceQuota`，GPU requests 与 limits 均为 4，账面配置为账号上限 4、等级授权 3。证据在 `target/review-r39-coordinator/r39-release-wire.log`。 [W5 报告](W5-R39-RELEASE.md)

离线发布包 `target/prepare-r39-release-0ef48c8`，单张 Policy 镜像 `636de15a…` 和正式 `lab-gpu-t4` 模板归档。OCI 与导入检查通过，Policy 镜像替换的 Kubernetes 服务端试算通过。门户与 Runtime 沿用当前版本。本轮尚未导入镜像或更新现网。

发布顺序是导入镜像，滚动更新 Policy，导入正式模板为同一 slug 下的非默认版本。用现有 `r22a` 临时验收双卡和命名空间配额 4，停止后核对用量回零并恢复原额度。确认通过后，才切换默认模板与发布 `max_gpu_cards=2` 的环境。其他成员继续按照自己的额度和审批创建。

现有 `lab-gpu-t4` 的默认版本 `1e23c016-a61c-46ce-be13-5f662bef7b97` 和环境版本 `127ee7bf-3d1f-4f31-8d44-d4aa5a9509b2` 已读回核对。发布保留旧版环境供回退，Policy 回退用现有 `0dd9bc17…`；现场未发现待回收的试点工作区。包内 `tools/control.py`、`template_release.py`、`release_smoke.py` 分别用于更新回退、版本管理和现场验收。
