# W2 R6E-A：注销矩阵与清理证据

分支 `worker/w2-round6-auth-evidence`，起点 `4247ece`；仅回环合成，无 root/集群/真实数据。

## 1. 正确的 IdP 注销

- 旧 `DELETE /admin/realms/<realm>/users/<id>/sessions` 实测 404，已删除该错误流程。
- 改为 **`POST /admin/realms/<realm>/users/<id>/logout`**，实测 **204**；Coder Cookie/token
  仍 200，B 不受影响。
- 所有管理动作均检查状态：密码重置 204、停用 204、启用 204、IdP logout 204、
  Coder suspend 200、activate 200、删除 key 204。

## 2. 完整四凭据矩阵

A=alice，B=bob；每行动作前先确认 A Cookie、A token、B Cookie、B token 均 200 且
UUID 各自正确；动作后按同一身份复核（B 另外 mint 了独立 API token）：

| 动作 | A Cookie | A token | B Cookie | B token |
| --- | --- | --- | --- | --- |
| IdP 密码重置 | 200 / same UUID | 200 | 200 | 200 |
| IdP 停用（后启用） | 200 | 200 | 200 | 200 |
| IdP logout（204） | 200 | 200 | 200 | 200 |
| Coder logout | **401** | 200 | 200 | 200 |
| Coder suspend | **401** | **401** | 200 | 200 |
| 删除 A API key | 200 | **401** | 200 | 200 |

删除前确认目标 token 仍 200；删除后仅该 token 401，A Cookie 与 B 全部不受影响。
结论：IdP 三动作不会自动撤销 Coder 会话；Coder logout 只撤当前 Cookie 而被测 token 仍有效；
suspend 使 A 两种凭据均失效；删除 key 只撤该 key。候选接线需显式调用官方 logout/suspend/
delete key，不能假设 IdP 同步。

## 3. E6 清理证据（7/7）

`auth5_cleanup_test.py`（exit 0）：

| 用例 | 证据 |
| --- | --- |
| startup 异常 + terminate 不退出 | 事件顺序 `terminate → wait → kill → wait`，最后一次 wait 时 `killed=true` |
| 缺 kill→wait 的反例 | 只 kill 不 wait 的 fake 被判定拒绝 |
| Coder 私有 config/cache | argv 含 `--global-config <run>/coder-config`，env `CODER_CACHE_DIRECTORY=<run>/coder-cache` |
| DROP 失败 | 注入异常，返回含库名的脱敏失败；main 存在失败时返回 1 |
| 真实 Ctrl-C（握手） | 就绪文件确认 child 存活、本次 `auth5_75ab8ae4` 库存在后才发 SIGINT；退出 **-2**，该库无残留 |
| 正常结束 | 真实 `auth5_oidc.py` exit 0 |

实现修正：
- `start_coderd` 首次 wait 超时后：terminate → wait →（超时）kill → **最终 wait**；
  Keycloak 结束路径同样 kill 后 wait。
- Coder 使用 `--global-config <run>/coder-config` 与 `CODER_CACHE_DIRECTORY=<run>/coder-cache`，
  目录 0700；未改 HOME/系统配置/共享缓存。
- 数据库只在 `CREATE DATABASE` 成功后登记；不按前缀扫删。
- 输出目录 0700，日志/结果 0600；清理失败使 main 返回非零。
- Ctrl-C 测试不再固定 sleep：通过 `AUTH5_READY_FILE` 握手，确认本次资源归属后才发信号。

## 4. 命令与结果## 4. 命令与结果

```sh
python3 scripts/experiment/auth5_oidc.py         # E1/E2/E3/E5, exit 0
python3 scripts/experiment/auth5_cleanup_test.py  # 4/4 cleanup, exit 0
python3 scripts/experiment/auth5_workspace.py     # E4, exit 0 (30 cases)
```

## 5. 未完成（不属本批）

B 的客户端来源限制、C 的有数据迁移与剩余写对照仍待验收；本批完成不等于 R6E 整体通过。
