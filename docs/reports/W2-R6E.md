# W2 R6E：E1–E6 实测结果

分支 `worker/w2-round6-auth-evidence`，起点 `3f2afee`。仅回环合成：Keycloak 26.8.2 +
JDK 25.0.5.0.2、官方 Coder v2.38.7、随机 PostgreSQL；无 root/集群/真实数据。

## E1 同一账号撤销矩阵 — 通过

A=alice、B=bob，均显式命名 Cookie；A 另有 API token。每步同时检查 A cookie、A token、
B cookie，A UUID 始终一致：

| 动作 | 结果 |
| --- | --- |
| IdP 密码重置 | A cookie/token 仍 200，B 200 |
| IdP 停用 | A cookie/token 仍 200，B 200 |
| IdP 会话注销 | A cookie/token 仍 200，B 200 |
| Coder logout | A cookie 401，A token 200，B 200 |
| Coder suspend | A cookie/token 均 401，B 200 |
| 删除 A API key | A token 401，A cookie 200，B 200 |

结论：IdP 侧动作不会自动撤销 Coder 会话；需显式官方 logout/suspend/删除 key。

## E2 候选拒绝未知身份 — 通过

同一随机库以 `ALLOW_SIGNUPS=false` 重启：已绑定 bob 全新 OIDC 登录 200；
允许域内未预建 `qa-unbound@users.coder.invalid` 登录后 `/users/me` 401，用户行数 5→5；
域外 mallory 同样 401。

## E3 登录后回跳 — 通过

enabled 已绑定 alice 全新会话：`redirect=/lab/` 认证成功且最终 path `/lab/`；
`https://evil.example` 与 `//evil.example` 均未跳转外部（final host 127.0.0.1）。
Cookie 处理使用标准 CookieJar；仅对本地 HTTP 表单 POST 显式回放已限定 jar 的 Cookie
（Keycloak restart cookie 在 Python jar 下不重放），并加 `guard()` 只允许 127.0.0.1/::1。
日志不输出 code/state/token/Cookie 原文。

## E4 非空 workspace + scoped token — 通过（30/30）

`auth5_workspace.py` 修正 job 路由为 `organizations/<org>/provisionerjobs/<id>`，非 200 立即报错。
真实流程：文件 201、模板版本 201、import succeeded、模板 201、workspace 201、build succeeded、
GET 200、参数 `cpu=4`、owner/id 与创建一致。

- 第二个 owner 有非空 workspace；受限 token 与 owner 同 scopes token 均读取到对象（200，owner 正确）；
- 受限 token：self/template/own workspace/build/parameters 200；
  建 workspace 403、stop 403、delete 403、建模板/用户 404；
  改名的官方固定版本返回 **500 + `rbac: forbidden`**（权限拒绝以 500 暴露，按显式 rbac 文本判定，记录该状态缺陷）；
- all token：创建 201、build succeeded、停止 201、删除 201。

## E5 空 email 迁移 — 通过（无 workspace）

随机库临时 `DROP CONSTRAINT users_email_not_empty`，构造 email='' + 5 位 PBKDF2 行；
空邮箱无法登录（401）；映射到 `legacy@users.coder.invalid` 并恢复约束后，旧 5 位密码登录 201，
`convert-login` 后 UUID 不变、`login_type=oidc`、Policy Home UID/GID/project/volume 不变。
未在该用户上创建 workspace，因此“有工作区迁移”仍未被本轮证明。

## E6 进程与清理 — 部分

- coderd 每次 Popen 后立即登记；启动 wait 失败、异常、超时都会 terminate/kill 并 wait；
  结束时遍历所有登记进程。
- 每次使用唯一 `target/auth5/run-*`，随机 Coder/Policy 库；finally 删除本次创建的库，
  DROP 失败打印有界错误，不静默吞掉。
- Keycloak 进程在数据库创建异常前启动的极端路径仍未包进同一 try，未完全关闭。

## 复现

```sh
cd services/lab-policy
python3 scripts/experiment/auth5_oidc.py     # E1/E2/E3/E5, exit 0
python3 scripts/experiment/auth5_workspace.py # E4, exit 0 (30 cases)
```

日志/结果在 `target/auth5/run-*`（忽略目录）。转换与 `oidc_merge_state` 的旧限制已解除；
未声称真实浏览器/TLS/生产部署通过。
