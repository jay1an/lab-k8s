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

## 3. E6 清理证据

`auth5_cleanup_test.py`（exit 0，4/4）：

| 用例 | 证据 |
| --- | --- |
| startup 检查异常 + terminate 不退出 | fake 进程 terminate 被忽略，代码 `kill` 后 `wait`，killed=true、waits≥1 |
| DROP 失败报告 | 注入 DROP 异常，`cleanup_databases` 返回 1 条含库名的脱敏失败；main 在存在失败时返回 1 |
| 正常结束 | 真实 `auth5_oidc.py` exit 0 |
| 真实 Ctrl-C | 启动真实 Keycloak/Coder 后 SIGINT，进程退出 0，PG 中无新增 `auth5*` 残留库 |

其他：
- coderd `Popen` 后立即登记；启动 wait 失败、异常、超时会 terminate→（必要时）kill→最终 wait。
- Keycloak 结束路径同样 kill 后 wait。
- 数据库只在 `CREATE DATABASE` 成功后登记；不按前缀扫删。
- 输出目录 **0700**，`coderd.log`/`keycloak.log`/`results.json` **0600**（实测
  `run-d468f1a2`）。
- Coder 使用独立 config/cache 与随机库；未改 HOME、系统配置或共享镜像。

## 4. 命令与结果

```sh
python3 scripts/experiment/auth5_oidc.py         # E1/E2/E3/E5, exit 0
python3 scripts/experiment/auth5_cleanup_test.py  # 4/4 cleanup, exit 0
python3 scripts/experiment/auth5_workspace.py     # E4, exit 0 (30 cases)
```

## 5. 未完成（不属本批）

B 的客户端来源限制、C 的有数据迁移与剩余写对照仍待验收；本批完成不等于 R6E 整体通过。
