# W2 R6E-C1：有真实工作区的旧账号迁移

分支 `worker/w2-round6-auth-evidence`，起点 `78433ea`。仅回环合成：官方 Coder v2.38.7、
Keycloak 26.8.2/JDK 25、随机 Coder/Policy PostgreSQL；模板仅 `coder_parameter`+
`terraform_data`，无 Agent/K8s/hostPath/local-exec。未读真实账号/Secret。

## C1.1 迁移前的真实数据

`auth5_migration.py` 实际创建：

- 模板 + 版本；A（amy）workspace `cpu=4`、B（ben）workspace `cpu=3`，build job 均 succeeded；
- 迁移前在 Policy 随机库应用完整 migrations，插入 A/B 的 `subjects`、READY `homes`
  （UID/GID/project/volume/hard_limit）及与实际 workspace/template/version/build ID 关联的
  `workspace_bindings` + reservation；binding 非空。
- baseline 快照：A/B UUID、workspace/build/template/version ID、参数、Home 与 binding 字段，
  保存在 `target/auth5/run-*/baseline.json`（0600）。
- 这是绑定元数据 fixture，没有创建 Kubernetes/NFS 资源。

## C1.2 空 email 与一次性映射

- 停止自己 Coder 并 wait；仅在随机 Coder 库 `DROP CONSTRAINT users_email_not_empty`，
  构造 A 的 `email=''` + 5 位 PBKDF2 legacy hash。
- 新邮箱从不可变 UUID 生成：`legacy-<uuid>@users.coder.invalid`。
- 映射前空 email 无法用该标识登录（401）。
- 先映射 A，再尝试把 B 改为同一标识及大写变体 → 唯一索引拒绝，事务回滚，B 仍为
  `ben@users.coder.invalid`。
- 恢复并验证 `users_email_not_empty` 存在；重启官方 Coder 后 A 用旧 5 位密码 + 新 email
  登录 200，UUID 不变，原 workspace/build/参数可读。
- 旧 hash 仅作合成兼容 fixture，不作为日常注册/改密方案。

## C1.3 OIDC 转换

- Keycloak 的 amy 使用同一管理员控制 email、verified、稳定 sub。
- 旧密码会话发起官方 `convert-login`，用 **`oidc_merge_state`** 完成；DB
  `users.login_type=oidc`。
- 丢弃旧 Cookie，全新 CookieJar 实际 OIDC 登录 200，UUID 仍为原 A；候选
  `ALLOW_SIGNUPS=false`，无同名新账号。

## C1.4 整链对比

- 新会话 GET 同一 workspace/build/parameters：ID、owner、template_id、`cpu=4` 不变。
- Policy `subjects/homes/workspace_bindings`（UID/GID/project/volume/home_claim/关联 ID）
  与 baseline 完全一致，未删除重建。
- B 用自己会话仍可读 `cpu=3`；B Home/binding 不变。
- 保留标识的 users 行数为 1，无替身 A。

## 命令与结果

```sh
python3 scripts/experiment/auth5_migration.py   # exit 0，13 项通过
```

## 边界

随机库中的身份/关联证明，不证明真实 NAS 文件、NFS 硬配额、PTY/IDE 或生产迁移。
回滚边界：email 映射可恢复字段；OIDC 转换后仅改回 email 不能恢复原密码登录，需要
按官方 convert/凭据流程处理。未执行 root/集群/真实库/网关。
