# 原 W2：完成实际主路径，不再等 W1

沿用原工作树 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence` 和分支，从当前 `430f8a9` 继续。不要新建 worker/分支，也不要改 W1/W3 产品。中央文档在 `/home/jay1an/coder/development`，不在你的工作树里：

- `docs/reports/COORDINATOR-R16J-REVIEW.md`
- `docs/coordination/workers/ROUND16K-POLICY-CLOSURE.md`
- `docs/coordination/SSD-TASK-WIRE-R16H.md`

W1 实际 report 与 backend 读回接收本轮已通过，保持。当前不是等接口：W1 `6821385`（实现 `5d609eb`）、W3 `8e8cc05` 都已提交，直接 `git show`/归档读取。无需 W1 再交相同契约。

1. **修实际 claim 主路径。** `handleClaimSSDTask` 仍用 `SSDBackendForSpace` 的 backend.UID/GID/ProjectID；后者没有查询 space/identity，storage_path 也未输出。改为权威 space/登记身份的 UID/GID/project/个人路径，backend 只供物理源。两个合法用户 32/48MiB、UID10000/10001、project100000/100001 都要经实际 Client 成功，不能以拒绝第二人代替功能。个人路径贯穿 execution/DesiredState/admit/NFS，不信用户路径。缺登记拒绝保持。
2. **接现有 W3 JSON，不另造包络。** 实际 `policy.Client.ReportSSDBinding` 发送 `{owner_id,revision,ready,evidence:{space_id,pv,claim,pv_uid,pvc_uid,claim_ref_name,claim_ref_namespace,claim_ref_uid,server,share,capacity_bytes,bound}}`。当前 handler 解平铺字段会丢掉 evidence。采用现有生产者形状，校验 route space/owner/revision/各卷和实例关联、容量>=目标、server 与后端一致、share 与**本人 space.storage_path**一致；不是后端共用 nfs_path。等待中的 ready=false 可更新等待状态，错误/旧证据不得篡改既有绑定；双 flag 才 READY。现有 driver/Retain/RWX 由 W3 实际读取，不要求其未发送的另名字段。
3. **字符串备份代次及真正持久化。** W1 实际生成 `backup_generation:"gen-…"`；修改模型/迁移/扫描/结果写入，不转成伪整数。成功保存生产者的 generation、consistency_mode、source_snapshot_at、completed_at、files、bytes，核对合理完整结果再更新最近成功时间；旧失败不抹成功或让工作盘失效。当前 ReportSSDTask SQL 没写 generation/mode/files/bytes，completed_at 用了接收端 now；只加结构体和列不算完成。保持任务身份/租约/代次检查及幂等重放，不要求 sync 的 effective_bytes。公开 DTO 不泄露路径/lease/凭据。
4. **容量在入口统一规范化。** 当前公开配置 33MiB+1B 仍原样写入，W1 要整 MiB 后才可执行。向上取整、检查溢出，再用于同一事务的 desired/预算/任务/实际下发；扩容拒绝保持原账本和目标。不要只改测试直接用整 MiB。
5. **完成原任务的 backend/node 分派。** 登记执行 worker 的受控 backend/node，claim 只租本范围任务，A 不能先领 B 再报错。改动如需 W1 claim 客户端增加范围字段，先提交最小明确契约并报告具体签名；同时完成以上 1–4，不因这个增量停工。不得把普通用户参数当可信执行节点，或为每人复制整盘容量。
6. **结束前亲自跑共同入口并修到绿。** 先提交产品，再执行：

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-native-smoke.py \
  --storage-ref 6821385 --policy-ref <你的最新已提交ref> --runtime-ref 8e8cc05
```

日志具体看 `client.log`/`flow.log`，不是只看编译或自建 fake HTTP。当前四个失败已由统筹复现；Runtime 成功后测试会继续真实 sync 申请 → W1 实际临时文件发布 → PG 保存结果和最近成功时间，不能跳过、删断言、SQL seed READY 或重写生产者 body。另有单独 sync 序列化诊断，不当整链成功。测试时钟是明确合成；脚本只在自有随机库写并最终 DROP，不访问真实平台。

交 `docs/reports/W2-R16K.md`，列实际命令、双方和 Runtime ref、输出目录、已执行与未执行、节点分派实现或具体跨方依赖。报告须与实际方法和 SQL 一致；不再写“等 W1 小 ref”或把新增字段当已完成持久化。全量旧测试只按涉及兼容部分运行，不替代共同入口。

仅本机合成/临时目录/fake 内核/自有随机 PG；不 root/SSH/kubectl/真实库/Secret/个人数据/下载/导入/部署/自动消息。/data SSD 限定、系统盘排除及旧 Home/CPU 保持。W5 等统筹核对本轮结果后再启动。
