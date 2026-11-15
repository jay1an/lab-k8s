# W2 R6E 续办：E4 实测与其余项状态

分支 `worker/w2-round6-auth-evidence`，起点 `3f2afee`。仅回环合成，无 root/集群/真实数据。

## E4：非空 workspace 与 scoped token（已实际执行）

`services/lab-policy/scripts/experiment/auth5_workspace.py` 修复了 job 轮询路由为
`/api/v2/organizations/<org>/provisionerjobs/<id>`，非 200 立即报状态与脱敏 message；
终态含 `canceled`；owner 断言改为 GET workspace 的 `id`/`owner_id` 与创建结果比对。

实测（随机 Coder/Policy 库、内置 provisioner、`/tmp/tf-mirror` filesystem mirror，
模板仅 `coder_parameter`+`terraform_data`）：

- 文件上传 201、模板版本 201、import job **succeeded**、模板创建 201；
- workspace 创建 201、build job **succeeded**、GET 200、参数 `cpu=4` 可见；
- owner/id：返回 id 与创建 id 相同，owner_id 与预期账号 UUID 相同；
- 第二个 owner 的非空 workspace 构建成功；受限 token 读取该 workspace 200 且 owner 正确；
  owner 角色的同 scopes token 同样 200；
- 受限 token：读 self/template/own workspace/build/parameters 均 200；
  创建 workspace 403、停止 403、删除 403、创建模板 404、创建用户 404；
- all token：同用户创建 201、build succeeded、停止 201、删除 201。

**失败 1 项**：`scoped-token-denied-workspace-update`——PATCH 改名返回 **400**（不是 403/404），
因此不能证明是授权拒绝。未把它算通过；需要该请求的官方校验原因后再断言。
本轮 E4 结果：**28 通过 / 1 失败**，整体 exit 1（脚本因该断言返回非 0）。

## 其余项：本轮未执行

- **E1 撤销矩阵**：未按同一账号 A 的 Cookie/API key 与 B 对照逐项重做；旧结论作废。
- **E2 候选拒绝未知身份**：未以 `ALLOW_SIGNUPS=false` 重启同库验证。
- **E3 回跳**：未用 enabled 已绑定账号验证 `/lab/` 与外部/协议相对 URL 限制。
- **E5 空 email 迁移**：未在随机库临时移除约束演练映射；不把约束存在当迁移证明。
- **E6 启动清理**：workspace 脚本已用唯一输出目录、随机库并 finally 清理；但 coderd
  启动失败路径的“Popen 即登记”仍未实现。

## 复现

```sh
cd services/lab-policy
python3 scripts/experiment/auth5_workspace.py   # 28 pass, 1 fail, exit 1
```

日志/结果在 `target/auth5/run-*`（忽略目录，0600）。未声称 E4/E1–E6 全部通过。
