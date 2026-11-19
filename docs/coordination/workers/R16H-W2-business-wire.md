# 原W2：按定稿协议完成SSD业务主线

以6ec56a8/314c231为基线。原五个HTTP修复已通过，**不再仅重跑这五项交第一版**。本轮主线是你负责的真实任务执行输入、预算/身份、挂载字段生产者和调度。直接读中央文件（原分支未包含也用绝对路径）：

- `/home/jay1an/coder/development/docs/coordination/SSD-TASK-WIRE-R16H.md`
- `/home/jay1an/coder/development/docs/reports/COORDINATOR-R16G-REVIEW.md`

1. 先把**统筹已定协议**实现为正式类型/迁移/受保护配置或登记/真实HTTP小提交：owner_id、provision/resize/sync、完整execution、配置revision、lease/renew、READY/FAILED及有效报告字段。W1不再设计另一个协议；你提供node/mount/UUID、统一UID/GID与SSD project、容量粒度/inode、profile引用。来源是受保护登记，不是公开PATCH；无能力/身份不下发缺字段可执行task。
2. 小提交同时提供运行入口和一份真实HTTP脱敏claim/report样例，供W1/W3立即对接；**交后继续后面业务，不停在契约或再等待W1写API**。中央`r16g-api-to-runner_test.go.txt`已用公开API生成revision=1任务，真实W1仍KeyError；W5的SQL revision=0不用于重开已过的配置代次修复。
3. 完成受控backend/node预算事务和承诺、已有统一身份与SSD登记、并发不超卖/扩容/不支持缩容明确拒绝。当前1670/869GiB只是观测，不直接当批准预算；源只/data SSD、系统盘排除；普通成员不能选择路径/节点身份。
4. 按协议两阶段Ready：W1报告后端证据→PROVISIONING；DesiredState真实输出完整ssd；W3实际Bound报告→同时确认backend/binding才空间READY。实现runtime binding-status接口/角色/owner/代次/容量/UID一致验证，避免两边互等。sync READY只更新备份结果/成功时间，不变硬额度/配置revision；合法重放返回同结果，过期/旧代次拒绝。
5. 完成真实Decide constraints.ssd、volume_claims，以及admit和**原生lab-policy-helper**的ssd_claim/ssd_ready生产者。字段从同一已核验空间读取，无空间保持旧CPU；不是只公开/me/ssd或返回一份示例。
6. 完成定时调度并实际挂main，持久settings、启停、单活动、重启、失败重试和NAS不可用语义；可注入时钟测试，不等真实NAS。保持last_success只成功发布后更新、失败不禁用SSD。
7. 在随机PG/实际HTTP完成基本开通与一次手动备份回报，再与W1/W3按小ref对接；只有fake内核，不能假装真实EDQUOT。报告分别给预算/调度/生产者和实际链证据，不只go test全绿。若某项实际技术阻塞，指出具体接口/字段并完成其余实现，不以root/旧修复结束本轮。

交`docs/reports/W2-R16H.md`；原branch，独立提交，随机PG finally DROP。无真实库/Secret/private/SSH/kubectl/root/现场写/下载/新worker/自动消息。
