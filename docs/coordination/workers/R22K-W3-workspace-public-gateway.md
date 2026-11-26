# 原 W3：修工作区连接仍使用旧网关地址

沿原工作树/分支、R22J `3ac049e` 继续，不开新 worker/分支。只改你负责的 Runtime 网络配置、受控 CPU 模板部署输入/必要小回归和自己的报告，不覆盖中央 operator，不 sudo/SSH/真实 API/库/Secret/网关/NAS/用户文件，不下载或构建镜像。

## 已过，不要返工

R22J 已上线。r22a/r22b 的 1/2Gi Longhorn RWX Home 实际 READY、initialized=true，nas-main；三个真实 CPU Workspace 各1CPU/2Gi已在两compute运行。跨节点双向fsync读写、UID/GID31011/31012、跨用户API拒绝、伪造Deployment挂载的真实server dry-run拒绝、B直连A share-manager/NAS2049阻断，以及本人正常API手动备份在新NASCompleted与成功时间对齐已过。停止/重建与资源释放由统筹继续收尾，账号/盘/工作区将保留。不要重做这些或再开 W5 轮次。

## 唯一连接阻断

- 当前网络以 `deploy/platform/network-current.json` 为准：control 192.168.1.205，compute .210/.211；公开 Coder 域名 .205，现有 HTTPS/CA/OIDC 正常。host 443 实际仅监听 **192.168.1.205:443**。
- 生产 CPU 模板 `lab-cpu-small`：template UUID `68050cc3-94a0-4f31-95ba-8cefacb957fd`，现 active version `e40be3c5-4e4b-4f52-982e-3b98cd16647d`，environment `cpu-vscode-web-v4-145-2`，两节点镜像均已缓存，**无需下载**。
- 真实工作区 Pod 的 `hostAliases` 仍将 `coder-candidate.lab.internal` 指向 **10.0.0.179**。容器 curl 官方 `/bin/coder-linux-amd64` 在连接阶段 ConnectionRefused，Agent 一直 connecting，尚无可用 Web Terminal/IDE 连接。
- Runtime `internal/project/project.go` 的 `workspacePublicGateway` 也仍硬编码 **10.0.0.179**，workspace egress 只允许该IP443。容器直接到新 .205:443 实测 Timeout；所以只改模板 hostAliases 还不够。
- CodeR 内部 service3000 对workspace当前按设计不开放，试探该端口超时不作为缺陷；**继续使用正式公开HTTPS，不放开内部3000、不跳TLS/CA，不为旧地址加宿主代理/改网关**。

有限事实在中央 `target/prepare-home-r22f/evidence/workspace-new-network-diagnosis.json`、`coder-current-network-policies.json`，只读，不读 private。初次新namespace另缺 `lab-coder-ca`，统筹已仅复制**现有公开CA**到这两个测试namespace，问题已解除；源操作器 `prepare_workspace_ca.py` 已保留步骤，不需要你重复补CA/扩大权限。

## 交付

1. Runtime workspace 公网出口网关使用受控配置，正式部署输入与当前 `.205` 一致，生成精确单IP TCP443规则，保留其它网络隔离；不把CIDR/任意地址交给普通成员，不再在业务源码硬编码历史IP。
2. 给统筹一个最小、可执行的受控模板**新版本**发布/变量配置交接，使其 hostAliases 同为 `.205`。复用当前模板源文件/官方Coder、已有provider与镜像缓存，不下载、不重建 workspace image；不要直接修改运行Pod或自己发布。模板ID保持，需说明与Policy实际模板/版本白名单的同步顺序，保留现有旧版本和停止的工作区/个人盘，不靠放开所有版本推进。
3. 定向检查生产Runtime生成的egress和实际准备发布的模板变量一致；现有旧IP兼容路由仍用于旧Home NFS，**不要删除它**。交最小ref、准确部署输入/命令及简短 `docs/reports/W3-R22K.md`。

目标只打通当前正式 HTTPS Agent 下载/注册；不新增功能/worker/镜像体系/全矩阵/SHA流程。统筹随后直接复测、构建必要的一个Runtime镜像并在原授权阶段执行，最终要真实Agent connected及连接接口验证，不能只凭Pod Running判通过。
