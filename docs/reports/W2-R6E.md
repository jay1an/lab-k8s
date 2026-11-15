# W2 R6E：鉴权证据补充（部分完成，未声称全绿）

分支 `worker/w2-round6-auth-evidence`，基线 `coordination-round6-auth-evidence-v1`（`3f2afee`）。
仅回环合成：官方 Coder v2.38.7、Keycloak 26.8.2、随机 PostgreSQL；无 root/集群写/真实数据。

## E1 撤销矩阵：未按本轮要求重做

R6D 脚本中 reset 后读取的是另一个用户的 `fresh_opener`，该对照无效。本轮未完成
“同一账号 A、显式命名 Cookie/token、逐行动作、B 对照”的完整矩阵；不沿用旧结论。

## E2 候选拒绝未知身份：未执行

尚未以 `ALLOW_SIGNUPS=false` 重启同一随机库验证已绑定账号可登录、允许域内未知身份被拒、
数据库无新用户。Mallory 域外 403 不能替代。

## E3 回跳：未执行

未用 enabled、已绑定账号完成 `/lab/` 正常回跳与外部/协议相对 URL 拒绝；脚本仍存在
手拼 Cookie 到表单的调试路径，不能作为生产安全证明。

## E4 非空 workspace/build/parameters：已起步但未通过

已实现 `services/lab-policy/scripts/experiment/auth5_workspace.py`：

- 自建最小模板（仅 `coder_parameter` + `terraform_data`，无 Agent/K8s/hostPath/local-exec）；
- `POST /api/v2/files` 201、`templateversions` 201；
- 私有 `TF_CLI_CONFIG_FILE` 使用 `/tmp/tf-mirror` 的 **filesystem_mirror**（network_mirror 的
  file:// 被 Terraform 拒绝，已修正）；日志显示 `Terraform has been successfully initialized!`；
- 但 provisioner job 在等待窗口内未进入 succeeded，脚本以 job timeout 退出；
  未完成 template/workspace/parameter/scoped-token 断言。

失败命令与错误：`python3 scripts/experiment/auth5_workspace.py` →
`RuntimeError: job timeout <job_id>`；job 日志见 `target/auth5/run-*/coderd-ws.log`。
未把 202/201 当成成功，也不声称 E4 通过。

## E5 空 email 迁移：未按本轮要求演练

R6D 只证明官方 `users_email_not_empty` 约束存在；本轮未在随机库临时移除约束构造旧行、
再映射保留域并恢复约束，因此不算旧空 email 迁移证明。

## E6 启动清理：部分

脚本每次使用唯一 `target/auth5/run-*`、随机库、realm，finally 删除本次创建的数据库并
终止已知进程；但 coderd 启动失败路径（Popen 后 wait 异常）的进程登记仍未完成，
本轮未改，不能声称已关闭。

## 实际执行记录

| 命令 | 结果 |
| --- | --- |
| `auth5_workspace.py` | 文件/版本创建通过；job timeout，exit 1 |
| 旧 `auth5_oidc.py`（R6D 版） | 未在本轮重跑，且其 E1 对照无效 |

## 未完成与下一步（具体）

1. E4：延长 job 等待并读取 job error（当前仅见初始化成功），再完成 workspace/参数/scoped token。
2. E1/E2/E3：按 A/B 账号与 `ALLOW_SIGNUPS=false` 重启重写断言。
3. E5：随机库构造旧 schema fixture；E6：进程启动即登记。
