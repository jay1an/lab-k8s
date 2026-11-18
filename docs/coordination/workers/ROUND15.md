# 第十五轮：先完成CPU试点，再接镜像环境目录与申请

沿用原W1、W2、W3、W4，不新开worker/分支。中央起点 `a4c550c`，新契约设计绝对路径 `/home/jay1an/coder/development/docs/coordination/IMAGE-ENVIRONMENTS-R15.md`。先读它与中央AGENTS最新状态，再读自己文件。用户手动启动并转交提示词，统筹不自动向其他任务发消息。

**用户尚未转发时已补充按3090/4090/A100具体型号申请和分配，必须同读 [GPU-TYPES-R15.md](../GPU-TYPES-R15.md)。** 申请/审批/binding/调度须同一型号、显存规格和整卡数量，等级只是标签；当前只有T4，不宣称其他硬件可分配。W2先交增量契约，W3先CPU CEL不被新增GPU任务阻塞；不新增worker。

| 原worker | 提示词 | 交付重点 |
| --- | --- | --- |
| W1 | [R15-W1-images.md](R15-W1-images.md) | 环境镜像配方、Agent持久化、下载总限速、轻量Registry准备 |
| W2 | [R15-W2-catalog.md](R15-W2-catalog.md) | 增量契约/目录/申请审核后端，人工发布状态真实 |
| W3 | [R15-W3-cpu-and-versions.md](R15-W3-cpu-and-versions.md) | 先单独提交R15A真实CEL修正；再模板/环境版本接线 |
| W4 | [R15-W4-environments.md](R15-W4-environments.md) | 中文环境目录/需求申请/管理员审核，版本和停止含义 |

W3的R15A不等待其他三人，完成一个小提交便报告供统筹先接真实CPU；后续再做R15版本设计。W2优先交增量OpenAPI和样例供W4并行，W1提供工具/兼容性metadata样例。共享冻结契约由W2新增、统筹审查；不要各自定义互不兼容的JSON。

worker不执行root或任何真实集群/库/Secret/NFS/镜像导入/网关写。不要启动旧的本机候选、覆盖当前Home或角色预算。真实发布和验收由统筹完成。限速为所有任务合计5MB/s：本轮仅W1可按统一锁和受限出口下载，其余禁止独立外网拉镜像/包；都先复用现有缓存。
