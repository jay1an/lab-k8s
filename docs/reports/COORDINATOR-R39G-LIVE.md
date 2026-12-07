# R39G · T4 多卡试点现场验收

2026-12-07，新加坡时间。候选 `6af306e`。控制节点已导入并发布 Policy `0dd9bc17…`、门户 `1b53f06b…`。上线后验证 `/gpu-types` 总余量四、单节点上限二，旧环境登记仍为单卡，门户正式构建与源码版本一致。CPU 与原单卡入口返回 200，活动模板版本保持原样。本次使用现有 GPU 工作区镜像及非默认模板版本 `6bb1e041…`，模板的启动白名单只有 `r22a`。

| 验收项 | 现场结果 |
| --- | --- |
| 申请和审批 | 成员申请四张标准 GPU，管理员部分批准三张，GPU 申请的 CPU 和内存均为零 |
| 两台计算节点 | `lab-t4-01` 同一个工作区拿到两张，`lab-t4-02` 另一个工作区拿到一张，三张 UUID 不重复，每张显存 15360 MiB |
| CUDA 与存储 | 三张 T4 分别运行 CUDA 运算，结果均为 285。两个工作区都能写个人盘，`/datasets`、`/models` 均为只读 |
| 跨节点连接 | 同账号两工作区双向 TCP 通过。每台节点各用一张卡跑 PyTorch NCCL `all_reduce`，两进程都得到求和 3 |
| 第四张 | 授权上限 `grant_concurrency` 拒绝，失败作业未生成 Pod |
| 停止回收 | 按 Coder 正常流程停止并清理试点工作区，CPU、内存、GPU 和工作区账本均归零，四张 T4 恢复可用 |

试点授权已撤回，`r22a` 原账号预算恢复，命名空间 GPU 上限恢复一张。三份现有 PVC 的 UID 和规格保持，Home `READY`。试点非默认版本已归档。证据在 `target/prepare-r39g-pilot.Wyixks/evidence/`，包括 `post-pilot.json`、`cross-node-nccl.json` 和 `fourth-card-rejected.json`。

## 推广前需要修正的配额投影

试点临时账号预算为四张，批准三张时，Kubernetes `ResourceQuota` 的 GPU 上限显示七张。实际准入仍按三张拒绝了第四张。对应 `services/lab-policy/internal/store/runtime_ops.go` 的 Runtime 配额投影仍将等级授权与账号预算相加。W2 后续核对准入与投影，等级授权只用于限制该池可使用量，同时保留旧型号授权的既有预算语义及停止回收。复现数据见 `quota-projection-observed.json`。默认模板仍为单卡，扩大试点范围前须复测。
