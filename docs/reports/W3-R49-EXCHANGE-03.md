# W3 R49 交换区第 3 轮

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 起点 | `e6f72beb` |
| 源码提交 | `5d21049f` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R49-EXCHANGE-03.md` |

只修改 `deploy/coder-candidate/r49/access/` 及本报告；未改中央验收脚本、W1/W2 文件、
正式模板、Nextcloud、集群、NAS、真实数据或凭据。

## 修复

- `NextcloudAdapter` 在关闭状态拒绝 `session()` 与 `refresh()`，不再只让
  `mount_plan` 返回 disabled 而允许取得可读会话。
- 通过适配器建立并持有的会话绑定适配器 epoch；关闭适配器后旧会话永久撤销，
  即使重新开启旧会话仍拒绝，必须由启用状态重新取得会话。
- 两用户独立绑定/根目录保持；工作区会话和 `ExplicitTransfer` 的独立授权不受
  Nextcloud 适配器关闭影响。
- `external_storage_plan` 强制 `root` 恰好为 `/<本人 storage_id>`。省略时派生；
  显式指定 `/`、另一用户 root、多级路径、百分号编码、大小写变体、点段、尾斜杠
  或额外子路径均拒绝。
- 保持上一轮的分片/摘要/中途撤权、短写、原子 hard-link 发布/改名、显式选择与
  授权目录限制，以及 1000..2147483646 UID 范围。
- 保留六字段合成契约、`workspace_plan` 的本人预绑定 claim、`/exchange`、无
  `emptyDir` 回落、`enable_sharing=false`、服务端凭据引用及默认关闭策略。

## 测试

候选目录：

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint/deploy/coder-candidate/r49/access
python3 -IB -m unittest discover -s tests -v
```

结果：

```text
Ran 16 tests in 0.035s
OK
```

新增覆盖：默认关闭时 session/refresh 拒绝、开启后关闭旧会话永久拒绝且新会话可读、
两用户各自根和列表隔离、主机关闭不影响工作区/显式传输、拒绝转分享、`external_storage_plan`
root 覆盖正反例（含 `/`、另一用户、多级路径和编码变体）。

中央组合测试（本地提交后）：

```sh
bash /home/jay1an/coder/development/scripts/review/r49/combine.sh \
  Joint.test_handoff Joint.test_closed_adapter Joint.test_wrong_root \
  Joint.test_lifecycle Joint.test_stop_during_upload
```

结果：

```text
test_handoff ... ok
test_closed_adapter ... ok
test_wrong_root ... ok
test_lifecycle ... ok
test_stop_during_upload ... ok
Ran 5 tests in 0.093s
OK
```

`git diff --check` 通过。测试只使用合成账号、随机 storage ID、临时目录和进程内适配器。

## 未验证项

- 未连接真实 Nextcloud/WebDAV、真实 NFS、Kubernetes、NAS、真实 OIDC/账号或服务凭据。
- 未证明 NAS 两个人 UID 都映射 99 的现场导出问题；独立 NAS UID/root squash/路径
  隔离仍依赖 W1 的隔离证据，Nextcloud 外部存储真实生命周期/刷新/撤权仍依赖 W2 契约。
- 本次只运行任务指定的五个组合用例；未把未运行用例、模拟结果写成现场验收。
  真实联调、现场启用和按用户恢复演练等待统筹。
