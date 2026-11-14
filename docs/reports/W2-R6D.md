# W2 R6D：AUTH5 转换闭环与旧账号迁移

分支 `worker/w2-round6-auth-finish`，基线 `coordination-round6-auth-review-v1`（`9b4f69b`）。
仅回环合成：Keycloak 26.8.2（JDK 25.0.5.0.2 Microsoft）+ 官方 Coder v2.38.7
（SHA-256 `5f21f1f1…891859`）+ 随机 PostgreSQL。未读真实 Secret/账号/Keycloak，无 root/集群写。

## 1. 转换参数与真正闭环

- 转换起始 URL 改用 **`oidc_merge_state`**（前端 `SingleSignOnSection.tsx` 的实际形式）；
  原来的 `state` 被官方拒绝为 Incorrect login type。
- 转换后不再用旧密码 Cookie 判定，而是：
  1) 查询随机 Coder 库 `users.login_type` → **oidc**；
  2) 全新 CookieJar 经 Keycloak 重新登录 → `/users/me` 200，UUID 等于原 `bob_id`；
  3) Policy 合成库的 Home `uid:gid:project:volume` 前后一致。
- 结果：`convert-login-persists-oidc`、`convert-login-fresh-session-same-uuid`、
  `convert-login-switches-to-oidc`、`convert-login-keeps-home-identity` 全部通过。

## 2. 旧空邮箱与改名

- 固定官方 v2.38.7 的 `users` 表有 **`users_email_not_empty`** 约束：空邮箱状态在本版本
  无法写入（实测 UPDATE 被拒）。因此迁移必须先把旧账号映射到内部保留域
  `@users.coder.invalid`，不能保留空 email。
- 合成用例：保留域账号 + 5 位旧 PBKDF2 哈希 → 旧密码登录 201；改 username 后仍 201；
  `convert-login` 后 UUID 不变、username 保持改名值、Home 身份不变。
- 迁移权限/步骤：一次性由管理员更新 email 字段（保留域）+ 可选 username，再走官方
  `convert-login`；旧哈希仅在合成库模拟兼容，不作为日常改密方案。回滚：保留原 email/username
  快照与 UUID 映射，失败时恢复字段，不重建账号。

## 3. 撤销矩阵（实测）

| 动作 | 已有 Coder Cookie | 结论 |
| --- | --- | --- |
| IdP 停用账号 | 仍 200 | 不会自动撤销，需显式官方 logout/撤销 |
| IdP 密码重置 | 仍 200 | 同上 |
| 官方 `/users/logout` | 401 | 显式注销有效 |

API token 撤销未单独跑（需真实 key id 流程），按同一官方 key 生命周期处理，报告中不称已验证。

## 4. 身份与回跳

- 未知身份（`mallory@other.invalid`，非允许域）→ **403**，不自动建号。
- `redirect=https://evil.example` 登录后最终仍停在 127.0.0.1，无开放重定向。
- 未把 owner/IdP 角色映射为 Lab 管理员；预建/绑定策略与拒绝未知 subject 的设计保持。

## 5. 未完成

- 非空 workspace/build/parameters 的 scoped token 正负例：本轮未创建合成模板与本地
  provisioner，空列表 200 不作正例；写入/启动/删除/改模板负例同样未测。
- 真实浏览器/TLS/网关验收；本实验是 HTTP 协议模拟（标准 CookieJar、受限回环目的地）。
- 旧账号的批量迁移工具与现网执行。

## 6. 复现与产物

```sh
cd services/lab-policy
AUTH5_INPUTS=/home/jay1an/coder/development/target/review-round6-joint/auth5-inputs \
  python3 scripts/experiment/auth5_oidc.py   # exit 0，29 项通过
```

每次运行使用 `target/auth5/run-<随机>`、独立 realm `lab5`、随机 Coder/Policy 库；
成功/异常/超时/中断都在 finally 删除本次创建的库并终止自己启动的进程。日志 0600，
报告不写 token/code/state/cookie；`target/` 已被忽略，仅提交源码与报告。
