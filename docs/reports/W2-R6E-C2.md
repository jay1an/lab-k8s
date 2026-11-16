# W2 R6E-C2：同一 owner 的只读/全权 scope 写权限矩阵

分支 `worker/w2-round6-auth-evidence`，起点 `131e701`。仅回环：官方 Coder v2.38.7、
随机 Coder PG、内置 Terraform provisioner、最小模板（coder_parameter+terraform_data）。
未启动 Keycloak，未连接 Kubernetes/真实账号。

## 身份与 token

- S=service 账号（Coder owner，仅合成正对照）；成员 A/B。
- 从同一 S 签发：
  - RO `scopes=[workspace:read,template:read,user:read]`
  - ALL `scopes=[all]`
  - lifetime 3600s（纳秒 3600000000000）
- 两 token `/users/me` 均 200，UUID=S。
- 成员 A 另签发同 scopes RO。

## 读取

- S.RO 读取 A 的 workspace/build/parameters：200，workspace ID/owner=A，build.workspace_id=A，
  参数 `cpu=4` 非空；模板读取 200。
- A.RO 读 self/own workspace 200；读 B 的未共享 workspace **404**（不额外授予跨 owner 角色）。

## 写矩阵（同目标、同完整 body）

| 写操作 | RO | RO 后未变 | ALL 同 body | ALL 效果 |
| --- | --- | --- | --- | --- |
| 创建 workspace | 403 | GET 404，未创建 | 201 | build succeeded |
| 启动 workspace | 403 | 无新 build | 201 | job succeeded |
| 停止 workspace | 403 | 仍 running | 201 | job succeeded，状态 stopped |
| 改规格/参数 | 403 | 参数仍 cpu=4 | 201 | 新 build 参数 cpu=6 |
| 删除 workspace | 403 | 对象仍存在 | 201 | delete job succeeded，GET 410 |
| 改名 | **500 + rbac: forbidden** | 名字仍 svc-main | 204 | 名字 svc-renamed |
| 改用户资料 | **500 + rbac: forbidden** | name 仍 Service | 200 | name Service Renamed |
| 改模板资料 | **500 + rbac: forbidden** | description 未变 | 200 | description scoped-matrix |
| 创建模板（未绑定 version） | 404 | 列表无 sc-new | 201 | 列表出现 sc-new |
| 创建用户 | 404 | 无 scuser 行 | 201 | scuser 出现 |

- 404 行为官方隐藏存在性；ALL 对**相同** name/version/body 的 201 证明对象/请求有效。
- 三处 500 均带结构化 `unauthorized: rbac: forbidden`，业务字段未变，ALL 同目标成功；
  单独归类为官方错误码兼容差异，不改成 403、不改上游。
- 所有异步 ALL 操作轮询 `organizations/<org>/provisionerjobs/<id>` 至 succeeded。

## 命令与结果

```sh
python3 scripts/experiment/auth5_scopes.py   # exit 0，29 项通过
```

## 边界

随机库中的 scope/角色证明；不证明生产凭据、真实 NAS/PTY/IDE。S 的 owner 仅本机正对照，
不授予普通成员，不映射为 Lab 管理员。
