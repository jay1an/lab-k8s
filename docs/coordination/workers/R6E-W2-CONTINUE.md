# 给原W2：继续原R6E，完成全部E1–E6后再交验收

最新派工已调整为[R6E-A](R6E-W2-A-session-cleanup.md)：本批只完成E6+E1；
其余要求保留待后续分批验收。下方是此前完整续办清单，不作为A批的即时工作范围。

这不是新轮次。继续你现有`worker/w2-round6-auth-evidence`（当前`0e4c180`），保全工作树。
先读统筹目录`docs/reports/COORDINATOR-R6E.md`，原`R6E-W2-auth-evidence.md`仍完整有效。
无需新worker/分支，不重复cherry-pick统筹已导入的原提交。统筹不代写你的实验或产品实现。

## 已查明的阻塞，按这个方向修

1. `auth5_workspace.py:wait_job`请求错路由：你查`/api/v2/provisionerjobs/<id>`，实际一直404；
   正确为 **`/api/v2/organizations/<org_id>/provisionerjobs/<job_id>`**。
   让轮询显式接收org_id，或读取相应templateversion/workspacebuild.job；对非200立即给
   状态码/脱敏message，不再吞404后说任务超时。官方终态是`canceled`。
2. 统筹已实际跑出：原请求4次404时，正确接口200且job=succeeded；独立诊断仅改查询URL，
   原9项及额外owner/非空cpu=4两项全部通过。模板/provider/provisioner均可用，
   参考`scripts/review/r6e-workspace-review.py --diagnostic-path`，但不要修改统筹QA冒充产品修复。
   无需再延长无效等待、重下工具或等待外部模板。
3. 修`workspace-owner-and-id`：取实际GET workspace JSON，比较id等于创建返回id、
   owner_id等于预期账号UUID；不能用参数请求200或者存在某个ID作正例。
   创建/读取/job失败应终止依赖它的步骤，保留具体错误；其余独立阶段仍继续。

## 完成顺序与交付门槛

先做不依赖workspace的部分，再合并E4，防止一个轮询错误阻塞全部任务：

- **E6**：进程Popen成功立刻登记，wait异常/超时/Ctrl-C也停止并wait；自己的数据库清理失败
  不静默吞掉。为workspace实验加私有config/cache和0600日志，不改系统或共享缓存。
- **E1**：按原提示词6种动作，分别对同一A的已有效Cookie和API key做前后核对，B对照；
  不再reset Alice却读取Erin，实际验证并记录需显式调用的官方撤销API。
- **E2**：ALLOW_SIGNUPS=false重启同一随机库，已绑定账号全新登录成功，允许域内未知subject
  被拒且无新Coder行。原true开关演示不能当正式候选证明。
- **E3**：enabled已绑定账号确实认证成功，再验证`/lab/`正常回跳及外部/协议相对跳转限制；
  标准CookieJar和已知origin约束，不手拼全部Cookie，不记录完整敏感URL/正文。
- **E5**：随机库模拟旧空email行，停Coder后演练元数据映射、恢复官方约束；不碰真实数据，
  不把新schema拒绝空值当迁移证明。保留可与E4结合的同UUID/owner/Home证据。
- **E4**：修正确轮询，创建非空workspace/build/参数，然后实际mint受限scopes及all对照。
  必须补跨owner实际读取、创建/启动/停止/改规格/删除及用户/模板写拒绝；有效同目标请求
  用all正对照证明确实可写，不能拿过期/坏请求/不存在对象作拒绝正例。
  同一个有数据workspace在转换前后ID/owner/build/参数与Home/binding保持。详见原R6E指令。

不要在尚未实现token用例时把文件名中的scoped token当已完成。独立诊断9+2不是E4全部通过。
也不要求本轮开发现网批量工具或部署同步器；保持原合成证明范围，避免扩大任务。

维护明确的E1–E6任务清单，逐项实现、执行和记录。一个阶段失败就输出具体命令/HTTP状态/
job error后推进其他独立项目；不要在完成一个起步脚本后结束，把其余未做项留为“下一轮”。
完成后更新原`docs/reports/W2-R6E.md`与AUTH5-EVALUATION，旧结论标历史，报告source_ref、
可重跑命令及实际通过/失败；所有必测项目执行通过才给整体exit0。本次续办报告仍叫R6E。

不执行root、集群写/server dry-run、真实库/账号/现有Keycloak、网关/DNS/TLS、宿主socket/
NFS/配额或部署切流；4190保留。只用自己loopback服务、随机库和无外部资源模板。
