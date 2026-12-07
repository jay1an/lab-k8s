# R39 · 正式双卡发布验收

2026-12-07，候选 `0ef48c89fdff3883b6f3a52fdab9d7891036182d` 通过 W5 和现场验证后发布。Policy 滚动更新为 `localhost/lab-policy@sha256:636de15a56fb6bda61493e2cd81e9262167e555b573eb1f2f3933ec998c93d22`，门户及 Runtime 沿用现有镜像。[W5 报告](W5-R39-RELEASE.md)

| 验收项 | 现场结果 |
| --- | --- |
| 命名空间配额 | 账号标准 GPU 上限临时设为 4 张，获批 3 张。实际 Kubernetes `ResourceQuota` 的 GPU requests 与 limits 均为 4。 |
| 同节点双卡 | 非默认版本在 `lab-t4-01` 实际启动。容器读到两张不同 UUID 的 Tesla T4，每张 15360 MiB。两张卡的 CUDA 运算均得到预期结果 285。 |
| 工作区存储 | 个人盘读写通过，NAS 公共 `/datasets`、`/models` 只读访问通过。 |
| 停止与回收 | 试验工作区停止并删除，GPU 可用量 4 → 2 → 4，账本回零。测试授权已撤销，`r22a` 的原账号额度和命名空间上限已恢复为 1 张。三个既有 PVC 的 UID 和 spec 核对一致，个人盘仍为 READY。 |
| 默认版本与入口 | 双卡版本通过验证后设为同一 `lab-gpu-t4` 模板默认。用 `r22a`、`r22b` 的实际登录会话读回默认版本、环境目录和 GPU 参数 0、1、2，门户标准 GPU 入口及 Coder 创建页均返回 200。 |
| 发布范围 | `r22a` 和 `r22b` 的标准 GPU 账号额度各为 1 张，创建双卡需要账号与批准额度均足够，并有同一节点的两张卡可用。CPU 模板活动版本仍为 `9d821070-0147-4519-b58e-527049e8a7cd`。 |

正式模板版本为 `f2a85a93-8470-45fc-b038-b0ac1d83bcec`。门户环境版本为 `r39-t4-dual-0ef48c8`，目录 ID 为 `927aacca-bc8e-4777-8b31-2637c96a36e8`。旧单卡版本 `1e23c016-a61c-46ce-be13-5f662bef7b97` 和对应旧环境留作回退。发布未重启已有工作区。

现场证据位于发布包 `target/prepare-r39-release-0ef48c8/evidence/` 的 `release-quota.json`、`release-smoke.json`、`pilot-cleanup.json` 和 `post-release.json`。此前跨节点 2+1 张和 NCCL 的证据见 [R39G 现场验收](COORDINATOR-R39G-LIVE.md)。
