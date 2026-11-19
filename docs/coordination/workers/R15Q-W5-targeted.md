# 原W5：补实际消费者漏检，按小commit分批验

继续自己的QA工作树/分支，不改产品。你的R15P两批报告已读，两个旧库存bug绿、Jupyter healthcheck404/200发现有效，不重跑旧矩阵。本轮补以下范围：

1. **W1**：同时ARCHIVE=r15j旧归档、REF=旧993d…时现脚本仍exit0，原两单独负例漏掉了配对替换。新脚本需锁本批2bfa/a72且精确回读ref+manifest；默认不ctr、失败不清缓存。HANDOFF不能让W3禁用现有tini→NSS/CA→Agent启动链。CPU镜像本体旧双UID全版本不重跑。
2. **W2实际HTTP**：中央 `scripts/review/fixtures/r15p-observed-http_test.go.txt` 有同墙钟/注入时钟的真实Handler，首次source_time保存成接收时间，更旧快照200，应该409。现Store倒退测试不能覆盖它；等小ref先验HTTP，再验年龄/来源失效、真实pump mock及硬件冻结。已过多卡/缩容/事务目标仅在相关变更后必要回归。
3. **W3 Jupyter**：你现9/9是直连Jupyter带base_url与token，不能称官方Coder同源代理/owner授权已过。模板实际token为空；healthcheck/App URL/服务器base_url/重定向/static/kernel WS需与Coder路径重写一致。用自己拥有的回环合成官方v2.38.7代理链做请求，至少清楚区分直连与代理层；owner正常、匿名/另一身份拒绝。没有实际代理证据就明确未测，不把14项Terraform字面断言替代它。
4. **W4**：公共gpu请求字段已到，等表单小提交后按W2真实JSON样例看body、型号显示、unknown容量、错误重试及账号隔离，不等真实GPU现场。

按各具体ref分别交 `docs/reports/W5-R15Q.md`，不等全部完工。无root/kubectl（含只读）/真实库/kubeconfig/private/Secret/用户Home或正在验收的workspace；只用自己新建并最终DROP的随机回环PG、自有普通用户测试进程/容器缓存，不创建特权Pod、不自动消息/新agent。CUDA只读元数据与CPU工具导入通过不等实际T4训练。
