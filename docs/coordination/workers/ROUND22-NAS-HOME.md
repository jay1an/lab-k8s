# R22：新NAS备份与真实用户Home

读中央 `/home/jay1an/coder/development/contracts/R22-NAS-HOME-PILOT.md`。原W1、W2、W3现在同时启动，W4暂停；不新开worker。W1先给target/class小handoff，W2先给身份/API输入；W3收到后组合。三人完成后再发原W5验收提示词。

| 顺序 | 人员 | 交付 |
| --- | --- | --- |
| 现在并行 | W1 | 新NAS独立target、小卷备份/恢复与NAS映射检查的具体材料 |
| 现在并行 | W2 | 两个新测试成员、可信身份/不同容量Home及审批API执行步骤 |
| 现在并行 | W3 | 新用户Home→CPU工作区→跨节点共享/隔离→备份的最小联合执行包 |
| 三方完成后 | W5 | 按准确ref定向验输入、实际组件接线、保留范围；不冒充现场通过 |
| 最后 | 统筹+用户 | NAS独立备份恢复→新Home试点→页面/权限/停止重建→启用新Home的NAS目标 |

各提示词为R22-W1-nas-backup.md、R22-W2-new-home-inputs.md、R22-W3-live-home-package.md、R22-W5-joint-only.md。

不重跑R21已过容量/扩容/旧UID/DTO/认证矩阵，不做额外SHA或重封大包，不迁移旧Home、不停control NFS/旧兼容路由。旧NAS基础IO已过；本轮新增必须验证的是Longhorn真正写入新NAS并恢复，以及真实用户Home接线与隔离。
