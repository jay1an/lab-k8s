# W2 R6C：清理旧 Secret 入口，落地 AUTH5 实测

分支 `worker/w2-round6-auth`，基线 `coordination-round6-closeout-v1`（`b5912e4`）。
未执行 root、集群写、真实 Secret/备份、现网 Keycloak；所有端口仅回环。

## 1. 部署遗留入口

`services/lab-policy/deploy/lab-policy.yaml` 删除了 `envFrom: secretRef: lab-policy`
（optional=false）。原聚合 Secret 不在新输入清单，且会注入旧 combined 凭据。
现在凭据全部由显式 per-key `secretKeyRef`（渲染 patch）提供。

复验统筹 `r6j-policy-environment.py`（复制并把 ROOT 指向本 worktree）：
合成 base+patch、真实 Policy 启动、`/internal/v1/runtime/desired-state` 返回
`coder.service_port=3000`、provisioner 正确，**exit 0**。

## 2. AUTH5 实测（真实 Keycloak + 官方 Coder）

工具：共享缓存 JDK 25.0.5.0.2（Microsoft）与 Keycloak 26.8.2，复制到本 worktree
`target/auth5/kc` 后启动；`start-dev` 显式绑定 `127.0.0.1` 随机高位端口。
脚本：`services/lab-policy/scripts/experiment/auth5_oidc.py`（不在生产启动链）。

通过：
- Keycloak 最短 5 位策略：`12345` 新建成功、登录 200；4 位被拒（400 `invalidPasswordMinLengthMessage`）。
- 管理员重置为 5 位混合 `Ab3!x`：204；新密码登录 200；**旧密码登录 400**。
- 官方 Coder v2.38.7 + 真实 OIDC：浏览器授权码流程经 Keycloak 登录页回调，
  设置 `coder_session_token`，`/users/me` 返回 `alice`、保留域邮箱
  `alice@users.coder.invalid`；`oauth_*` cookie 存在。
- 官方 Cookie + CSRF：带 `X-CSRF-TOKEN` 写 201，不带返回 400。
- IdP 停用账号后，已有 Coder 会话仍 200（**不会自动撤销**，需显式处理）。
- 旧 5 位账号 convert-login：返回 201 state；绕过 IdP 登录后 **Coder UUID 不变**，
  Policy `Home` 的 UID/GID/project/volume 前后一致。
- 旧空邮箱/改名/保留域设计见 AUTH5 报告；未直接写真实密码表。

失败/未完成：
- `convert-login-switches-to-oidc` 失败：回调后 `login_type` 仍为 `password`。
  已确认 URL 构造与 state 正确、UUID/Home 保持；登录类型切换未完成，未声称通过。
- 非空 workspace/build/parameters 的 scoped token 正例未执行：本轮未创建合成模板/
  provisioner，空列表 200 不作为正例；写入/启动/删除/改模板负例同样待补。
- 真实 TLS/入口、现网 IdP、禁用/撤销联动的完整矩阵未执行。

## 3. 之前成果保留

配置单测 20/20、`r6f-candidate-probes.py --section config` 16/16、恢复 dump/restore
自测、分角色 token 测试与全量 Go test/vet 均保留（未回退）。

## 4. 证据

`target/auth5/results.json`、`keycloak.log`、`coderd.log`（忽略目录）。
凭据/token/私钥未写入报告或 Git。
