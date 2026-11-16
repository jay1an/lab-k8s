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
| 改规格/参数 | 403 | 仍 stopped、无新 build、S 原参数 cpu=2 | 201 | 新 build 参数 cpu=6 |
| 删除 workspace | 403 | 对象仍存在 | 201 | delete job succeeded，GET 410 |
| 改名 | **500 + rbac: forbidden** | 名字仍 svc-main | 204 | 名字 svc-renamed |
| 改用户资料 | **500 + rbac: forbidden** | name 仍 Service | 200 | name Service Renamed |
| 改模板资料 | **500 + rbac: forbidden** | description 未变 | 200 | description scoped-matrix |
| 创建模板（未绑定 version） | 404 | 列表无 sc-new | 201 | 列表出现 sc-new |
| 创建用户 | 404 | 无 scuser 行 | 201 | scuser 出现 |

- 404 行为官方隐藏存在性；ALL 对**相同** name/version/body 的 201 证明对象/请求有效。
- 三处 500 用**结构化 detail 精确匹配**：
  - 改名/profile：`unauthorized: rbac: forbidden`
  - 模板：`execute transaction: update template metadata: unauthorized: rbac: forbidden`
  仅当 status=500、该 detail 精确相等、业务字段未变、同目标/同 body ALL 成功才认定被拒；
  单独归类为官方 HTTP 错误码缺陷。负例（message 提及、detail 缺失、非 JSON、未知 detail 夹带、
  错误 kind、非 500）均判失败，不靠正文包含。
- RO 前后字段证据：stop 前后 build ID/状态不变；start 仍 stopped 且无新 build；改参前 stop job
  succeeded 且状态 stopped，RO 后 build ID 不变、S 参数仍 cpu=2；delete RO 后 GET 仍 200 且未删除。
- 两份 fixture 格式：`tf/template/main.tf`（make_template）与 `tf/v2/main.tf`（create_version）
  在打 tar 前分别执行 `terraform fmt` 后 `fmt -check`，两者均 **exit 0**；测试记录
  `C2-template-terraform-fmt`、`C2-template-v2-terraform-fmt`。C2 现为 **32 项**。
- 所有异步 ALL 操作轮询 `organizations/<org>/provisionerjobs/<id>` 至 succeeded。

## 命令与结果

```sh
python3 scripts/experiment/auth5_scopes.py                # exit 0，31 项通过
python3 scripts/experiment/auth5_scopes_cleanup_test.py   # 5/5，exit 0
python3 scripts/experiment/auth5_oidc.py                  # 49 项，exit 0（共享 helper 回归）
```

## 清理语义

- `run()` 只在 `CREATE DATABASE` 成功后登记；tf 目录/配置准备、启动、业务、中断都在 run 内，
  任何失败都进入 `main()` 的统一清理。
- `main()` 消费 `cleanup_databases` 失败并返回 1；业务异常优先抛出。
- 针对性测试 5/5：DROP 失败令 main 非零；业务异常保留；CREATE 成功后 setup 失败会清库且无残留；
  CREATE 失败不登记；500 分类器正负例。

## 边界

随机库中的 scope/角色证明；不证明生产凭据、真实 NAS/PTY/IDE。S 的 owner 仅本机正对照，
不授予普通成员，不映射为 Lab 管理员。
