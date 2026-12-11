# R41 生产发布与到期试点

产品提交 `86bddf1b26bfd6adce3c4a7a8bf4c10e59491c8b`。控制节点发布包和现场证据位于 `target/prepare-r41-86bddf1.zWQWSb7z/`。

## 备份与发布

- 在任何服务切换前导出 Policy schema 29 的 PostgreSQL 自定义归档至包内 `private/policy-before.dump`，文件权限 0600。使用独立 PostgreSQL 18 成功恢复，复核得到 schema 29、4 个账号、4 个个人盘记录、0 个活动 GPU 预留。归档及恢复证据分别见 `evidence/backup-verified.json` 和 `checks/backup-restore.json`。
- 三个候选镜像在控制节点以 `imagePullPolicy: Never`、非 root、只读根启动探针通过。按 Policy、Runtime、Portal 顺序切换，三个 Deployment 均完成滚动更新。新 Policy 数据库 schema 30，账号和个人盘记录数量一致。
- 公有 TLS 下，成员和管理员登录后可访问相应门户接口，现有个人盘状态为 READY。Coder 和 Keycloak 退出都通过，重新登录需输入凭据。现场 Portal 构建元数据为 `86bddf1`。

## 自动停止范围

- 现有共享 Runtime 使用 `--mode=all`，自动停止关闭。独立 Runtime 指定 `--mode=expiry`，单副本、固定测试用户 `r22b`、本次借卡工作区及其 start build。专用 Policy 凭据访问范围外 owner 与普通 Runtime 接口均返回 403。
- 无 Cookie 的独立实测中，停止器的 Coder 凭据认证身份为 `r22b`，读取另一成员工作区返回 404。Pod 观测 ServiceAccount 在 `r22b` 命名空间可列 Pod，无法删除 Pod，在另一成员命名空间无法列 Pod。证据见 `checks/live-stopper-scope.json`。

## 生产实卡复测

两个工作区均由 `r22b` 通过现有 T4 模板启动，各占一张不同 T4。基础工作区 A 直接使用原有额度。临时工作区 B 通过正常申请及审批获一张额外 T4。授权于新加坡时间 2026-12-11 12:34:19 到期，独立停止器在 12:34:31 提交一次 Coder stop。B 的 Pod 退出后，账本不再占用这张卡，逐卡采集确认卡已归还。同时 A 的 start build、Pod UID、GPU UUID 均保持，CUDA 再测通过。另一个成员 `r22a` 的现有 CPU 工作区原构建持续运行。

验收取证后手动停止了本次创建的基础对照 A。两条测试工作区记录及个人盘保留，测试账号已用和预留 GPU 归零，四张 T4 均未分配。独立停止器仍绑定本次已停止构建，新的试点构建需要重新绑定，写凭据在试点中按 20 分钟签发。证据见 `checks/live-expiry.json`、`checks/live-stopper.log`、`checks/live-post-trial.json`。

门户工作区列表虽返回 200，B 停止后未返回 `extra_state`。直接核验 Policy 预留已释放，并通过逐卡采集确认归还。此显示缺口已记录为 [W2 修订项](../coordination/workers/R41-RELEASED-LEASE-DISPLAY.md)。
