# 原W2 接实际读回和个人身份 完成绑定及同步结果

继续105a876/b4b4c8d/50b8c9e原分支。读中央绝对根`/home/jay1an/coder/development`下的：
`docs/reports/COORDINATOR-R16I-REVIEW.md`、`docs/coordination/workers/ROUND16J-NATIVE-SMOKE.md`、`docs/coordination/SSD-TASK-WIRE-R16H.md`与`docs/coordination/evidence/R16J/backend-report.example.json`。

已经修好的严格两阶段/扩容RowsAffected等保持，不重开旧目标。本轮交**实际生产者与消费者接通**，并完成报告里仍未实现的binding/sync业务。

1. 当前ReportSSDTask解析仍要求directory_project/export两个verified字符串，实际W1已发送project_readback/owner_readback/quota_readback/export_state，因此即使补正确owner仍409。按共同JSON样例改成真实类型，核验projectID/inherit、实际owner、blocks/softBlocks（KiB单位）/inodes等与目标、export_state=READY及profile；不只复制预期值或在测试里手填标记。缺读回/不符拒绝，正常原生payload接受。
2. handleClaimSSDTask当前execution仍从backend取UID/GID/project，两个space虽独立登记，第二个task仍拿第一个人身份。改从space/ssd_identity取个人字段，backend只供节点/挂载/物理预算。提供受保护身份登记入口/方法/CLI并使用统一POSIX源；**首个用户也不能默认认领节点身份**。两个合法用户不同容量都要成功，不以拒绝第二个未登记用户代替完整功能。本人路径贯穿space→execution→NFS projection，禁止用户填路径。
3. **本轮完成binding-status接收**：采用W3现有`SSDBindingEvidence`字段（已在统一协议列全），验证owner/revision、space/pv/claim/claimRef/实例UID/server/share/容量；ready=false且对象未齐可以登记等待，但ready=true缺证据不能空间Ready。driver/Retain/RWX已由W3实际读取核验，不凭空要求生产者没发送的另名字段。错误/旧实例不篡改既有绑定；配置代次稳定，合法重放保持。
4. **本轮完成sync结果**：类型化保存backup_generation/consistency_mode/source_snapshot_at/completed_at/files/bytes，成功确认已提交代次才更新成功时间，不能只更新时间、忽略所有业务字段。失败保旧且工作盘可用，手动/自动单任务、关闭/重启/续租/重放有实际目标；无NAS不可假成功。
5. claim按登记backend/node分派，避免A领B任务再标错配；backend/identity映射固定，不把每用户复制整盘容量当解决方案。目标先规范为整MiB再计入预算/下发，避免前端允许的容量送到W1后才失败。当前数据盘可用只是事实，不自动seed真实预算。
6. 先交同样例可运行小ref供W1对接，然后继续3/4，不停在“后续再联调”。双方交付前运行共同脚本并给ref与输出；这是最低门槛，绿后还要真实W3绑定与一次原生sync结果。fixture初始化可随正确受保护身份登记调整，但核心断言不得删、跳过或改成接受失败。

交`docs/reports/W2-R16J.md`，明确共同门槛、binding严格接收、sync持久结果三项证据；原CPU/Home/身份接口保持。仅本机合成/随机PG finally DROP，无真实库/Secret/root/SSH/kubectl/现场/新worker/自动消息，不用全量旧测试绿代替这三项。
