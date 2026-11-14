# R5 最后接缝：W1/W2 补齐，W4 对共同版验收

继续原 worker，不需要新开。先读 `docs/reports/COORDINATOR-R5F.md`。原 24 场景全部通过，但真实 Lab Resources 与 Policy 联调发现正常源返回 503、CPU 量值和错误 cursor 问题。不是重跑原四人整轮任务。

共同基线 **`coordination-round5-joint-review-v1`**（包含四方修订与本次验收），保留旧分支；在合适的干净独立 worktree 切 `worker/w<n>-round5-joint`。报告写 `docs/reports/W<n>-R5J.md`，不修改统筹文档/状态。仅指导与验收由统筹负责，产品实现由对应 worker 完成。

| Worker | 本次任务 | 提示词 |
| --- | --- | --- |
| W1 | 来源聚合时间与非整毫核 CPU | [W1](R5J-W1-resource-wire.md) |
| W2 | 错误映射、schema 数字边界、真实 W1 联调 | [W2](R5J-W2-real-integration.md) |
| W4 | 共同版 LiveApi、连接术语与 URL 配置对照 | [W4](R5J-W4-live-acceptance.md) |
| W3 | 本机修订通过，无需返工；真实终端/IDE 待现场 | 无新开发任务 |

W1/W2 可同时补修；W4 可以先改术语/补客户端测试，不必空等。统筹收 W1/W2 提交后给出最终共同 ref，由 W2/W4 在该 ref 补真实跨服务/LiveApi 结果。不得在未包含对方修订的旧标签上宣称端到端通过。

关键复现命令 `python3 scripts/review/r5-cross-service.py`：只用 localhost fake Kube/Coder、**真实两个服务和实际 LiveApi**、隔离随机 PG 数据库；不需要 root/集群。它当前退出 1，日志/结果在 `target/review-round5/cross-service/`。常规测试与临时插入探针不同时运行，避免临时文件清理竞态。JSON 数字探针见 `scripts/review/policy-r5f-boundaries_test.go.txt`。

现有 v1.1/v1.2 schema 和接口路径不改，旧 24 项不能回退，不能在生产装 fake、减弱新鲜度校验、自动回退演示或修改现网来让验收通过。root/集群写/正式数据库、网关/证书/部署仍留给联合验收。报告明确实际执行、模拟边界、精确 ref 和未执行项。
