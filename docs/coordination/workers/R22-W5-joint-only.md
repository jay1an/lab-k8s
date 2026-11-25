# 原W5：三方齐后，验NAS与新Home接线

**等原W1/W2/W3的R22报告、小ref和handoff齐后再开始。** 沿用当前验收工作树，不新worker/worktree，不代修产品，不覆盖未提交报告/测试。先读中央 `/home/jay1an/coder/development/contracts/R22-NAS-HOME-PILOT.md`。不sudo/SSH/真实集群/库/Secret/账号/NAS，不下载。

只验本轮新增链，三方“准备完成”不能写成现场通过：

1. W1准确Longhorn1.13 target/class/Volume字段：新nas-main与旧default并存，新试验卷确实选NAS目标；Backup.spec不能塞无效target字段。脚本默认只读、缺真实输入拒执行，小卷真正备份恢复的通过条件完整；不把基础IO/available代Completed。
2. W2真实Policy接口/随机PG与W3真实消费者组合，两个新owner和不同容量、Namespace→claim→初始化→READY可达；另一owner拒绝，失败不刷新备份成功时间，不依赖手写READY或静态JSON冒充producer。
3. 正式Home class名称与精确校验一致；parameters不可patch的处理是明确受控发布步骤，旧PVC/PV/volume与default备份留存。Runtime/LH Volume写权限没有扩大；新owner白名单是追加且有界，旧owner保护未丢，旧Home/NFS/兼容路由未被删除。
4. W3包可直接交联合执行，新旧网地址一致；真实跨节点共享、跨owner/直NFS隔离、门户备份/成功时间和CPU停止重建的三方证据点明确。未操作NAS或浏览器时如实写待现场，不补造通过。

报告 `docs/reports/W5-R22.md` 写准确ref、仅本轮定向结果、可执行包路径及剩余现场步骤。不要重跑R21容量/扩容/旧UID/认证全套，不做SHA对账、不新建发布大框架；现场NAS备份恢复和真实网页由统筹+用户完成。
