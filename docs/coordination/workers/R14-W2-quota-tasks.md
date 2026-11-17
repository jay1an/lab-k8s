# 原 W2：前端额度到真实 Home 调整任务

沿用原 `worker/w2-round6-auth-evidence` / 原工作树，先安全合入 `coordination-round14-start-v1`，读 `contracts/R14-HOME-QUOTA.md`。这是新功能，不重跑身份/OIDC实验。现网身份与前端已正常，不能重置用户/预算或重播A1。

负责 `services/lab-policy/` 的model/store/API/migrations及必要内部契约：

- 管理员PATCH额度时，未建Home只存目标；已有Home目标变化则原子创建resize任务和处理中状态，不能只更新budgets。目标合法/MiB对齐；已建Home null/0不能解除硬限制。
- 现有使用中/预留计算资源拒绝调整；与admission共享账号级串行约束，防止resize/start竞态。W1还会独立查Pod，不能省略服务端检查。
- 目标与实际分开：home.quota.hard_limit_bytes只代表最近已验证值，初建不得把预算直接写为已落实配额。初建PENDING重设目标原子同步，LEASED不改；调整中同目标幂等、不同目标冲突。
- 扩展内部task operation（缺省provision）/previous_quota_bytes，report可带实际used_bytes；保留旧任务、身份、receipt和租约fencing。失败重试必须真正可领取（当前FAILED task重新调用RequestHomeProvision可能只改Home状态但队列仍FAILED，应修复）。
- READY必须是当前任务、正确主体、目标实际回读相等、原身份/Retain/NFS有效；旧结果不得覆盖新目标。失败显示最后确认值和错误，不假READY。
- desired-state quota增加home_storage_bytes并按共同契约计算，供W3正确投影PVC数/存储容量；不要把当前100Gi写死。NamespaceReady仍由Runtime真实上报，不手改DB。

尽量复用公开v1.1已有目标预算/actual quota/status/task/error字段，让W4无需换客户端；若必须扩展先书面说明，别随意改冻结接口。你可修改自己的内部Go DTO/migrations与内部扩展文档；W1自己的Python/schema由W1改，彼此不覆盖。

在独立随机PG中跑新增保存→领取→回报→页面读值的集成路径，涵盖并发/失败重试/旧任务/普通成员403/目标与实际不同，不重做Keycloak全矩阵。无真实库/账号/Secret/集群写、无root。交 `docs/reports/W2-R14.md`、迁移和部署/回退说明；不整包SHA，不新worker。
