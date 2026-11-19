# 原W2：阶段1后继续，必须交真实后端

沿用fc886f0原分支。旧external修复接受，不重开旧GPU矩阵。**本轮完成标准是迁移＋真实HTTP＋任务/同步业务，不再以契约交付结束。**

**用户盘点输入已到**：读 `docs/coordination/SSD-COMPUTE-FACTS-R16.md`。仅两compute挂/data的SSD可参与，系统盘排除；每节点/挂载/UUID登记，错挂不得当容量。当前可用约1670/869GiB不是预算，预留仍待配置；quota/NFS仍unknown，不从证据直接seed Ready/承诺额度。源信息只信任受保护执行器，不信任用户提交路径。现有代码工作继续。

1. 先修公开契约与样例不一致：`python3 scripts/review/r16-contract-examples.py --contracts-root <你的contracts>` 当前sync_settings.active_task=null失败。明确无空间/无活动任务/未知值的nullable与required、实际初始响应；数据开始/完成/source_snapshot时间与一致性模式不得互相冒充。不是只解析YAML/JSON语法。
2. **先独立小提交内部契约和实际样例**供W1/W3：受保护storage角色的能力登记/空间provision-resize/备份claim-report，任务lease/代次/重放/错误；desired-state每用户ssd、admit/helper全字符串及Decision.ssd。可沿用W3已有owner_id/claim/pv/nfs_server/nfs_path/uid/gid/ready结构，并加入space_id/容量/revision等必要值；CPU无SSD兼容。公开/me/ssd不能代替内部可信输入。发小提交后继续实现，不等下游整个任务。
3. 新增独立SSD表/迁移与公开6路由；角色/owner/CSRF/幂等、节点预算承诺并发锁、不同用户不同容量、同人多workspace只扣一份、无已执行报告不得Ready/effective。Home/预算/UID旧表不重建、不迁真实数据；UID/project由W1既有登记提供并验证，不自己分配。
4. 任务与回报持久化：provision/resize/sync lease、超时/重启/旧代次回报拒绝、失败可重试；desired保存不冒充生效。缩容低于实际用量拒绝，stop/delete workspace不回收个人空间；节点容量未知/不足不提供无限卷。
5. 同空间单同步任务，手动/定时幂等，用户可选启停/受控频率，成功提交后才更新last_success_at，失败保旧；NAS未配置真实Unavailable。snapshot与live_file_copy区分，关闭自动只停未来调度、不删备份。调度loop需实际挂main、可配置时钟/间隔，不能只定义函数未调用。
6. 接可信Ready SSD到desired-state/admit/helper/Decision，完整owner/UID/claim绑定让W3挂/work；禁止用户传入源路径/NAS目标/权限字段。正数Scratch继续拒绝，必要/tmp/ephemeral不变。
7. 用真正HTTP handler/进程＋随机PG＋合成Coder/W1回报测试权限、两容量并发不超卖、任务重放/重启、成功时间语义、source模式、无空间初始UI响应、旧CPU兼容。W1实际宿主未部署不阻止此链本机测试。最后交运行命令和脱敏请求响应，不能只有表或函数。

交 `docs/reports/W2-R16F.md`，内部小契约先交、后端随后继续。无真实库/Secret/现场/root/SSH/kubectl/新worker/自动消息，下载非必要不做。
