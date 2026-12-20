# R50 身份禁用与交换卷清退

2026-12-20 新加坡时间。隔离演练完成，正式单账号试点预检未通过。两个在用工作区及正式 Cloud 未改动。

## 现场记录

- 在 01 执行 `python3 -IBu scripts/operations/exchange_identity_trial.py`。独立回环 Keycloak 26.8.2 和仅 Unix socket 的临时 PG16。使用 Go overlay 运行 Policy 的真实存储层，使用测试 Home 前置条件。Keycloak 启用、禁用及重复禁用对应 ready 1、revoked 2、revoked 2。
- 在 01 执行 `python3 -IBu scripts/operations/exchange_offboard_trial.py`。首次试验 r50-check-984bdcd347aa 在 CLI 暂停步骤失败，现场已清理。改用 Coder 官方 UUID 暂停接口并回读状态。第二次 r50-check-4c28a2ec260f 全程通过。
- 临时 Coder 管理员和普通用户分离。真实 Agent 连入 lab-t4-01，另一个计算节点运行 DAV。Nextcloud 读取工作区写入的 65,539 字节，确认额外进程正持续写入并 fsync。
- 禁用临时 Keycloak 用户并注销，读回后交给 Policy，同一绑定核对 Coder UUID、Keycloak issuer/sub、存储 ID、PVC UID 及卷句柄。将专用试验构建者收缩为只允许读删 work，确认无创建权限。Coder 暂停返回 200，Nextcloud 禁用测试用户，管理员提交 stop 返回 201。Coder 回读 stopped，Pod 消失，撤销构建者绑定。
- 旧 Coder 会话、旧会话请求重建、新密码登录、Nextcloud 原 Cookie 读文件均为 401。试验用可更新的认证 Secret，保留不可变 TLS Secret，比较资源版本后发布禁用代次。等待实际 DAV 旧凭据 401，再移除个人挂载并回读，清退 DAV Deployment、Pod 和认证 Secret。重复同步仍为 revoked。对照 Cloud 账号根目录可读。
- 核验原 PVC UID 一致且没有 Pod 再挂载，另起只读核验 Pod 比对原文件，持续写入文件长度在 4 秒内不再增长。两轮临时命名空间、存储类、PV 和 Longhorn 卷均已清理。正式 Cloud 4/4，原两个工作区各 1/1，无重启。四个 Home 的备份均在 30 小时以内。
- Runtime 的 controller 与 admission 两包 TestR50 回归通过，三组 Cloud 撤权重试单测通过。

## 试点边界

此处由统筹脚本串联独立账号和测试服务。Keycloak 使用真实管理 API，但 Coder 与 Nextcloud 使用各自临时登录会话，绑定由测试工具显式提供。未验证生产 OIDC 自动同步、线上受控模板或正式准入。持续写入的证据只覆盖工作区，未覆盖正在上传的 DAV 大文件。未承诺禁用瞬间所有写入都已停止。不能把试验用构建者权限回收套用到共享生产账号。

只读预检发现正式集群缺 lab-exchange-longhorn，exchange PVC 数量为 0，lab-runtime-workspace webhook 未覆盖 PVC/PV。现有 Runtime controller 的 exchangeMountState 只报告旧挂载，未执行停机。Policy 存在受控 status 接口，仓库尚无常驻的 Keycloak 交换盘状态同步调用方。Cloud 卸载依赖测试回调。已安装的 coder-home-daily 不覆盖交换区。不能在这些条件下宣称正式账号能自动撤权，未开通正式账号。

[第九轮任务](../coordination/workers/r50-exchange-09/README.md) 分为 W1 单卷备份证据、W2 身份同步、W3 拦截和停机、W4 DAV 清退。统筹后续基于实际服务接口做候选合流，验证单账号限制、异常续作、准入、独立备份和回退。只在正式预检和真实权限路径通过后绑定一个专用验收账号，禁止直接用在读学生账号做禁用演练。
