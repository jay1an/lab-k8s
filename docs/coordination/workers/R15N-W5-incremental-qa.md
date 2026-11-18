# 原W5：按新修订做增量验收，CPU/GPU分别交结论

继续原QA工作树/分支，不改产品。R15M报告已读：GPU旧判据撤回正确，三项安全测试d6cfd94已合中央。统筹已把f8f849d的实际HTTP并发准入用例应用在W2 180e8bc：一200一409、活跃reservation1/available0，修复通过；你不需要在旧f8b4a53上再复现一遍当作未修复。

现在可同步开始阅读中央 `docs/coordination/workers/ROUND15N.md` 及对应W2/W3提示词。CPU现场脱敏事实写在W3提示词，禁止自行去kubectl或读取private取证。

- **CPU等W3新的Agent网络修订ref**：以实际provider生成init_script为消费者，核对下载/注册/后续连接目标与DNS/CA/最小出口同时一致，不将单env或curl版本检查当连接成功。复测既有可信workspace ID进入wrapper即可，不重复双UID完整大镜像检查。真实NFS/网页/终端仍由统筹现场验收。
- **GPU等W2新ref**：使用统筹新失败fixture `target/review-r15m-gpu/services/lab-policy/internal/store/coordinator_r15m_gpu_constraints_test.go` 及你的真实HTTP预留fixture，检查whole_card、当前tier/pool、mixed节点及真实内部约束；未知/过期容量拒绝。补一次事务失败回滚、commit不再扣、可信终止释放及重放计数。不要用直接SQL改state冒充可信终止链。
- W2容量刷新要防止覆盖活跃hold和重复计算同一个COMMITTED Pod；GPU元数据真实JSON需与显存/selector契约一致。选择少量有意义测试，准备好对应ref再跑，不用等全部CPU/GPU一起交。

交 `docs/reports/W5-R15N.md`，实际ref/命令/退出码与PASS/FAIL/未测分开；可以分两次交。随机回环PG必须最终DROP；无root/kubectl/真实库/Secret/个人目录读取、导入或部署，不新增agent或自动消息。不要重跑旧认证矩阵/整包SHA。
