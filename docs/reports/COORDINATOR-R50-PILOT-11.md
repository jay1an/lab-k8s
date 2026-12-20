# R50 第十一轮单账号隔离试点

2026-12-20。中央 4aad0606，用户确认两台计算节点离线入口通过。DAV 5224fcd3 在两台节点实际启动。正式交换区未启用。

## 现场结果

- python3 -IBu scripts/operations/exchange_offboard_trial.py，r50-check-70db83178a74。隔离 Keycloak、Policy、Coder、Nextcloud 34.0.6 和新 Longhorn 卷。真实 Coder Agent 与 DAV 同在 lab-t4-02。临时学生工作区写入 65,539 字节，Cloud 读回。持续写入 fsync 后禁用身份，暂停 200，停机 201。旧 Coder 会话、重启请求、新登录和旧 Cloud 会话均 401。旧 DAV 凭据 401，挂载移除，重复投影仍 revoked。只读核对原文件和写入停止，对照账号正常。使用统筹脚本和临时 builder，不代表正式自动撤权或 W3 执行器已接入。
- python3 -IBu scripts/operations/exchange_pair.py，r50-check-7eaa391a5b0c。独立模拟工作负载在 lab-t4-01，DAV 在 lab-t4-02。双向 5,242,893 字节匹配。02 Cloud PHP 实测 TLS 读 200、写 201、错密码 401、其他路径 404。
- 将临时计划中的 PVC UID 和卷句柄改用实际绑定值后，运行 python3 -IBu scripts/operations/exchange_retire_trial.py，r50-check-053e3be8f0ee。在 lab-t4-01 使用合流的 W4 编排器、真实单副本 Deployment、Secret 和隔离 Nextcloud。读回一个 ready 副本、旧凭据 401，卸载并清退。模拟删除成功后丢失回执，自动续作完成，再次调用未重复删除。原卷保留至测试结束，对照用户正常。使用端口转发，未创建独立 Service，受控逻辑命名空间与试验命名空间不同，适配器仅用于临时资源。
- python3 -IBu scripts/review/r50/backup_nas.py。模拟 ready 和 retained 卷观察，实际调度入口与 NAS 加密存储。替换卷两次均拒绝，未授权恢复拒绝，显式授权到独立目录后两版 5,242,893 和 5,242,894 字节逐字节一致。RAM 与 NAS 临时文件清理完成。尚无正式交换卷日备。
- 三次试验的命名空间、存储类、PV 均已清理。两工作区 1/1 和 Cloud 4/4，重启数 0。四个 Home 均有 30 小时内备份。

## 正式试点条件

生产 Nextcloud 只读查询 allow_local_remote_servers 为 false。隔离测试依赖全局 true，不能照搬。将 cloud/tests/fixtures.json 的首项单独交给 exchange_ctl.render_state，报 fixture must contain the two synthetic exchange users。[W4 后续任务](../coordination/workers/r50-exchange-12/W4.md) 处理单账号输入及定向访问。

统筹仍需接通受控身份同步、正式准入与 Retain 存储类、受限 Coder 停机权限、Cloud 挂载和独立停写观察下的日备恢复。保持正式授权关闭，不对学生账号演练停机。
