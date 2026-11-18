# 原W3：优先修CPU工作区Agent下载与连接，再消费GPU约束

继续原 `/home/jay1an/coder/worktrees/w3-round6-joint`、原分支。e9c346e的可信LAB_WORKSPACE_ID、CronJob own/other/unlabeled/conflict已合中央并复测；模板也已真实发布，不重做已过小修。共同CPU产品9272516。

## 现场脱敏事实（统筹提供；不要自行kubectl/private）

- 两控制镜像已由统筹更新，旧两RESERVED通过正常never_created链自动释放，账本预留归零。
- 既有CPU模板68050cc3-94a0-4f31-95ba-8cefacb957fd，新活动版本41da586f-f337-41bc-9577-5a43c2f6e31e，名字cpu-r15m-1，官方import succeeded。
- 普通成员创建workspace6616466c-be45-453b-ad63-5c2ca1ef83d5，build20ccce2c-45e7-4c06-bad7-480c3ca86e58 succeeded。真实Pod在lab-t4-02，Running/Ready；使用原缓存CPU镜像8b4e536d…，不是尚未导入的W1新工具镜像。
- UID10001、NSS身份、可信LAB_WORKSPACE_ID及NFS Home实际写文件成功；Runtime账本转USED2000m/4GiB/1ws。
- Agent状态connecting/created。Pod默认启动脚本重试下载：`curl: (6) Could not resolve host: coder-candidate.lab.internal`，随后`failed to download coder agent`。实际官方Coder SSH等待40秒超时，没有声称终端通过。
- 控制服务已有候选hostAliases/CA接线不等于workspace也有。工作区NetworkPolicy原来只显式允许同集群Coder服务3000及DNS等可信目的地；补了域名解析后还可能遇到HTTPS出口，需要一起核对，不能仅加hosts就交付。

## 先做CPU最小修订，不等W2 GPU

1. 核对实际provider生成的init_script下载和agent注册/后续连接URL，交付一个一致的可信网络方案：优先复用既有同集群Coder服务与已允许路径；如确需公开HTTPS，明确受控域名解析、候选CA与最小目的地址/端口出口。使用官方支持的URL覆盖/模板配置；不要不验证地假设单个env能同时改下载与注册地址。
2. 保留浏览器公开origin/OIDC回调/工作区应用公开URL；内部连接方案不改用户地址。禁止TLS跳过、任意外网、hostNetwork、hostPath、特权、控制面调度或关闭准入；不重做Home/CA/账号/镜像下载。
3. 可信变量不可由成员任填，不把任意URL或hostAliases当模板rich parameter。若需Runtime网络投影变更，单独说明对象/精确规则及回滚；不要求用户反复root试错。能只改模板就单独交模板commit，避免无必要控制镜像重建。
4. 目标测试要同时覆盖init_script消费者实际下载目的与agent连接目的、DNS/CA一致、最小NetworkPolicy目的地，以及外部/非预期地址拒绝；真实官方Coder本机合成协议正例可用。代码层只验证curl --version/字符串包含不等于连接成功，现场由统筹复验。
5. 当前CronJob诊断日志循环没有过滤managed namespace，现场每30秒为kube-system/旧服务等约17个namespace刷日志；且无标签Pod在日志循环之后才累加。顺手做小修，限定两个受管namespace并涵盖Pod，保留原保守退账规则，避免重复日志。

## 再做GPU（独立提交）

W2正在交R15N实际内部约束响应，原文档“读gpu_types表”不作为消费者接入。你可以先整理模板/Runtime字段与目标测试，实际接线等其schema+样例，不等全部后端。type_id不是硬件label；同型号/显存与整卡约束要落到实际PodSpec/最终准入，错型号、伪造/缺selector、混卡未知都拒，不能静默换卡。首轮真实仅T4。

交 `docs/reports/W3-R15N.md`，CPU小修先交，GPU另列进度。无root、kubectl（含只读）、真实账号/DB/Secret/Home/NFS/导入/网关写，不读target private；不新增worker或自动消息。需要现场事实请通过报告列出，由统筹提供脱敏数据。
