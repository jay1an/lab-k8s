# R23 定向验收

只运行新增的 3 个 Go / 4 个页面回归，不改 worker 文件、不连真实数据库/集群、不下载。
Go 用 overlay；页面用临时副本和已有 node_modules，结束删除副本。

```sh
cd /home/jay1an/coder/development
python3 scripts/review/r23-regressions/run.py policy --source /home/jay1an/coder/worktrees/w2-round6-auth-evidence
python3 scripts/review/r23-regressions/run.py portal --source /home/jay1an/coder/worktrees/w4-round6-joint
```

2026-11-26：W2 `9a8354c` 三项失败，W4 `a0debc2` 四项失败。
输出：`target/review-r23/{policy,portal}-regressions.log`。
这些测试不能替代最新 build 规格、部分数值、错误 owner/volume、时限及 409 的专项检查。

协议依据是统筹在官方 v2.38.7 上用现有三 read scopes 做的只读检查：

- `/api/v2/workspaces/{id}/agent-metadata`：404；
- `/api/v2/workspaceagents/{agent}/metadata`：404；
- `/api/v2/workspaceagents/{agent}/watch-metadata`：200，`text/event-stream`；
- 首事件为 `event: data`，data 是数组，每项有 `description.key` 与同级 `result`，
  result 包含 `value/collected_at/age/error`。

只读证据在 `target/prepare-home-r22f/evidence/r23-metadata-{route,watch}-probe.json`。
现网只有 CPU/内存等旧 metadata；测试将 key/value 替换成固定的磁盘合成样例，
**不代表现网已经采到个人盘用量**。没有记录 token、Cookie 或登录回调参数。
