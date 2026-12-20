# R50 正式单账号部署与初始化预检

2026-12-20。用户确认已预置镜像，现场核对 01 的 Runtime 0f33ddc0 和 02 的 Policy ae4be608。部署前 199 个提交已推送 origin/integration/review-round6-closeout 至 8e25db83，main 仍 b5d76d17。检查了新增历史文本中常见凭据、私钥及敏感文件类型，未发现真实凭据。未提交的 W5 修改、缓存和现场记录未推送。

## 已执行

- PostgreSQL 和 etcd NAS 备份状态验收通过，PG 最近隔离恢复为 12 月 20 日 02:17 SGT。exchange_release.py 滚动更新两服务。Policy 自动迁移 31、32，交换接口已启用。Runtime 配置两个独立发布者、CSI 身份及两个固定摘要。自动停机未启用。
- exchange_gate.py 将现场证书链用于独立的交换卷准入，测试未绑定 PVC 被拒。新增非默认 lab-exchange-longhorn（Retain，2 副本）及 lab-publisher 中两个不自动挂令牌的服务账号。
- exchange_pilot.py 经真实 Cloud 和 Coder OIDC、Policy 管理 API 验证普通验收账号 r44qaabf396，原工作区 stopped。仅此账号导入第 1 代，重复只读核对通过。exchange_volume.py 按受控发布角色创建该账号独立 10 GiB RWX PVC。Bound、claimRef、UID、驱动和卷句柄一致，两个副本分别位于 lab-t4-01 和 lab-t4-02。卷未挂载，副本 stopped，尚无挂载时健康证据。保留 target/r50-acceptance/ 下绑定与独立卷记录，不提交、不重建。
- 两台在用学生工作区各 1/1，Cloud 4/4，Runtime 和 Policy 各 1/1。临时发布 RoleBinding 均已删除。未操作原工作区和 Home，未给验收账号开放新目录。未发布 DAV、Nextcloud 应用或新版工作区模板，未宣称交换卷日备生效。

## 阻塞与恢复

真实工作区 LimitRange 最低 CPU 100m、内存 128Mi。exchange_init.py 首次 server dry-run 被拒，minimum cpu usage per Container is 100m, but request is 50m，minimum memory usage per Container is 128Mi, but request is 64Mi。仅改变请求值用 --check-minimum 重测，Webhook 明确返回 SECURITY_RULE: bootstrap resources must match the controlled limits。两次均未实际创建 Pod。scripts/review/r50/minimum14.py 对照现场 LimitRange 复现 bootstrap 和 DAV 两份清单不匹配。Runtime project.go 只为交换功能预留了 50m、64Mi。此前临时命名空间没有正式的 LimitRange。

[W1](../coordination/workers/r50-exchange-14/W1.md)、[W3](../coordination/workers/r50-exchange-14/W3.md)、[W4](../coordination/workers/r50-exchange-14/W4.md) 可并行。修复后重跑实际最小值检查、组合准入及配额测试，仅重新构建并滚动升级需要更新的 Runtime，保持 Policy、卷、代次不变。先执行 --check-minimum，再初始化原卷，核对双副本、共享管理器、UID 与权限。如果初始化时取不到挂载证据就保持 pending，不伪造 ready。然后继续配置专属自动撤权、定向 Cloud 和工作区、备份恢复。

停止路径为保留当前 pending 与未挂载卷并撤回临时权限，必要时按当前绑定和代次从管理员 API 手动撤销。不得直接删除 Retain 卷、回滚数据库或绕过准入。
