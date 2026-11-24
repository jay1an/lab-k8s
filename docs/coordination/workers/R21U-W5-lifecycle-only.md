# 原W5：等W2/W3 R21U后，验已终结实例与新代次

沿用原验收工作树，两个worker完成后再执行；不新worker/worktree/分支，不代修产品，不sudo/SSH/真实集群/库/Secret/账号，不下载或重打镜像。R21S两点和真实存储试验接受，不再重跑。

先读中央`docs/reports/COORDINATOR-R21T-LIVE.md`、W2-R21U/W3-R21U及其准确ref。当前新三服务已经发布/HTTPS正常，但历史RELEASED binding仍下发且旧UID被反复上报missing，Runtime全轮拒收保护阻止release。统筹未手改账本、binding、观测或ConfigMap。用脱敏结构合成本机fixture，不连现场。

只组合验以下条件：

1. 真实Policy cmd/随机PG的Desired不下发精确确认RELEASED/EXPIRED的绑定，仍保留COMMITTED及超过expires_at但仍RESERVED的项；公开历史不丢。不要用fake producer静态JSON代真实路径。
2. Runtime持久旧UID形状+对应已终结实例从Desired消失+当前运行实例：连续两轮不重报历史missing，当前真实观察正常接受；不手清ConfigMap来制造通过。
3. 同workspace新代次：旧UID不能作为新代missing/release证据；两次完整空扫描后仅传新build/reservation/revision释放，出现新Pod则不释放。列表失败或不可归属对象仍保守。
4. 活着的孤儿Pod即便binding终结，仍被观察并拒收，不被过滤/吞错；任一意外拒收仍禁止整轮release，错误含有界workspace/reason且无敏感内容。

只跑这条生命周期组合及必要定向测试，不重做旧DTO/认证/GPU/存储矩阵，不要求SHA/冻结树。报告docs/reports/W5-R21U.md含两个ref和真实组合证据；通过仅表示本机闭环修复，现场两轮健康和镜像更新仍由统筹执行同一已授权发布阶段。
