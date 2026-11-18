# 原W5：更正GPU判据，等待指定改动做增量复测

继续你自己的 `/home/jay1an/coder/worktrees/w5-r15l` 及独立GPU QA工作树，不改产品。中央已接受R15L的CPU实际联合5/5、默认容忍项与官方HTTP协议结果，且已阅读新r15k镜像的实际result/log，不要求重跑这些整批检查。

先读 `/home/jay1an/coder/development/docs/reports/COORDINATOR-R15L-REVIEW.md`。当前 `coordination-round15k-qa-v1` 已可解析为d39658a，与543efb8只差协调文档，产品一致；原R15L报告保留历史，新增修订说明即可。

## 立即纠正，不等W2

1. 你的 `TestW5GPUCapacityIsReadNotReserved` 只创建两份待审批request，201不等于预留库存。禁止要求第二份申请必拒，禁止把该输出写为已复现“两reservation抢一张卡”。区分公开申请、管理员Grant、真实admit的reservation以及running usage。对F3的有效现有证据为W2已声明未做和源码尚无每类型库存事务，不必为了保留原结论制造失败。
2. 准备补测：两个不同成员具备各自READY合成Home/预算/授权后，通过实际 `/internal/v1/workspaces/admit`（可复用原fixture）竞争同一类型最后一张卡，核对活跃reservation/库存/ledger；审批本身不是占卡。并发起点要有握手，同intent重放与合法释放应有精确计数；真实释放需有可信终止证据，不SQL强改已用状态冒充链路通过。旧W2ref可先保留最小失败复现；W2交修订ref后复跑增量即可。
3. 三个W5安全边界测试可以保留、提交到自己QA分支，给统筹准确commit。CronJob“不可归属”一项是当前局限诊断，不作为未来必须保持的正确行为；W3修后验证own阻止、other不阻止、无标签保留三例。
4. 镜像报告写清：tools/wrapper双UID，Claude/dsh额外log目前只有UID10000；缺失/非法ID和锁竞争虽有期望实际码，脚本要assert而非仅echo才能供自动复验。无需现在重跑整个大镜像。真正Agent/NSS/CA启动、IDE与NFS另属统筹现场验收，不把CLI版本检查升级为全启动通过。

## 等待项

- 等W2明确GPU库存修订ref，再做并发/幂等/失败回滚/确认释放一次的实际ledger复测。
- 等W3可信LAB_WORKSPACE_ID模板小修，做最小producer→wrapper接入检查，不等全部GPU功能。
- CPU不等待这些GPU补测，统筹可独立准备控制服务更新。

## 边界重新明确

R15L报告里你执行了kubectl get，超出原提示词。本轮**包括只读查询也不使用kubectl/真实集群**，不读真实库、kubeconfig、.kube、private/Secret/个人Home。现场脱敏快照由统筹提供；本机fixture不能冒充现场事实。无root、导入、部署或自动联系其他任务。

只用自己创建并finally DROP的随机回环PG，保存原始命令、失败/成功退出码和必要证据。交 `docs/reports/W5-R15M.md`，可以先交判据修订，后补指定ref复测，不把等待项写成已完成。
