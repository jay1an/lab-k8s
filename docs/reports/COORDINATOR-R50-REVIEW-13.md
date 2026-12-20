# R50 第十三轮合流和正式单账号预检

2026-12-20。中央 b32aeb37 合入 W4 9da79407、70cbe80f、ecea1a39、89f018a8，合流后 dc3925a1。Cloud 子树与 W4 一致。

- W4 test-local.sh 退出 0，73 项 Python 测试通过，含隔离 Nextcloud 34 定向访问及挂载替换保护。中央 single12.py 合流前后均 4/4。旧计划不会删除测试中后端或 ID 已变化的挂载。
- 合流后 combine.sh 7 项、pilot.sh 生命周期和 Kubernetes 服务端 dry-run、edges09.py 3 项及 joined09.py 3 项通过。后者使用隔离 Keycloak 和 PG，模拟 Kubernetes 及 Coder 执行器。
- exchange_retire_trial.py 在 r50-check-d2f4a308b942 使用新建 Longhorn 卷、lab-t4-02 实际 DAV 和隔离 Cloud。旧凭据拒绝、清退回执丢失后续作、已完成重放、对照用户和保留卷检查通过。临时资源已清理。这轮现场脚本仍走隔离普通 DAV，定向后端仅在 W4 隔离套件验收。
- 正式专用验收账号 r44qaabf396 的 Coder UUID 与 Policy 匹配，OIDC 普通成员，已有一个未删除工作区。Home READY，4 份 Home 备份在 30 小时内。正式 Cloud 回调 303、会话 200、datasets/models 均 207，上传入口正常。未启停已有工作区。
- 正式 Policy 没有 exchange_bindings 表，Runtime 与 Policy 未配置交换功能，未发现交换存储类、卷准入和定向 Cloud 应用。未授权挂载。待验证数据库备份和迁移、专属发布与停机权限、准入、单账号同步、定向 TLS、受控模板、停写观察与真卷日备恢复。单人试点须串行执行授权和清理操作，W4 应用 scope 本身不带代次。

## 只预置控制节点缓存

scripts/review/r50/control-build.sh 基于与现网摘要相同的两个 OCI 包离线构建。Runtime 0f33ddc0 在 01，Policy ae4be608 在 02，后者含默认关闭的单账号同步程序。两镜像已验证摘要、入口与二进制内容。仅在模拟 SSH 和 ctr 下验证过完整分发，现场需要交互 sudo 和 SSH。命令只导入镜像，不更新 Deployment、数据库或授权。

```bash
cd /home/jay1an/coder/development
bash scripts/operations/exchange_control_stage.sh --stage
```

目录 target/r50-control.l3yPd1h3 为本次构建缓存，未纳入 Git。重新构建后需重新核对并更新分发脚本里的目录和摘要。
