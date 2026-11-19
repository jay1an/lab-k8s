# 原W5：先补R15S占用回归，再验SSD增量

用户已确认当前验收结束，你的CUDA追加证据统筹已读取接受，不重做双UID只读根。复用自身QA工作树，先补中央刚复现的R15S占用回归，再按R16各小提交增量验，不代写产品、不等全员整批完成。

先读 `docs/reports/COORDINATOR-R15S-REVIEW.md`：fcd7874虽把externalIn传进事务函数，却未应用/写入。新 `scripts/review/fixtures/r15s-external-positive_test.go.txt` 与原同型占用、无Pod预留共3目标失败；拒绝旧快照before=after=0是空泛通过。收到W2小修后验证成功刷新external=1/available=1，原子拒绝before=after=1，原两目标绿；HTTP冻结仍绿。按确切ref交小结，不把406fed8结果代替fcd7874，不等SSD完成。

读中央SSD方案、ROUND16-SSD和W2已交增量契约。新场景：

1. 两个合成用户、不同SSD容量，可信身份登记一致；本人A/B两个workspace共享一份额度/同一空间，跨用户API/claim/PVC/路径/运行UID/容器覆盖与直NFS RPC绕过拒绝。静态负例不当真实NFS隔离证据。
2. 容量真实执行结果回报前不能Ready，失败不假成功；扩容/并发分配不能超卖，缩容拒绝不删文件；停一个workspace不影响另一个，删除workspace不删个人空间/Home。
3. 用户自动同步设置/手动立即同步、同空间重复任务、角色与CSRF；排队/开始不刷新last_success，失败保旧时间，成功提交后更新，关闭自动不删历史。重启/网络失败幂等；NAS满/未知进度不伪造成功/百分比。
4. 自有临时文件真实备份→全新目录恢复读回；符号链接/路径逃逸和源文件变化，不读真实用户文件。W1的fake quota目标与真实内核EDQUOT分开报告，真实跨节点/宿主故障统一留联合窗口。
5. W3实际消费者链、W4实际JSON/渲染/状态刷新/切账号，Scratch正数拒绝及页面不再提供入口。旧CPU/Home/Agent和环境/GPU页面兼容只跑相关目标，不重做完整认证/SHA矩阵。

测试仅自有合成进程/归档/随机PG（finally DROP）和已缓存工具，真实cluster/Secret/private/kubeconfig/用户Home不读写，不kubectl/SSH/root/下载/导入/部署。缺host能力列联合待验，不要求用户提前提权或自行用特权Pod实现。

交 `docs/reports/W5-R16.md`，逐项写实际commit、命令/判据、失败和未执行。原R15S结论单独保留，不能因SSD开发未完撤回已过CPU/GPU修复结论；不自动消息或新增worker。
