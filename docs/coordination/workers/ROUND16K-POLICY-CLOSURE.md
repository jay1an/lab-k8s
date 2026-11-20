# R16K 先 W2 接通，再 W5 整链

**本轮 W2 已交付并由统筹独立复验通过，下面为历史顺序。** 当前按 [R16L安排](ROUND16L-ACCEPTANCE.md)只启动原 W5；无需再给 W2 发送本轮同一任务。

**现在只发原 W2；这轮有先后顺序，不要同时启动 W5。** 不需要新 worker。

| Worker | 本轮安排 | 前置 |
| --- | --- | --- |
| [原 W2](R16K-W2-native-integration.md) | 修个人执行身份、现有 Runtime 包络、原生备份代次/持久化、容量规范化和节点分派 | 立即开始；W1 `6821385`、W3 `8e8cc05` 已可读取，不等新报告 |
| [原 W5](R16J-W5-full-flow.md) | 完整 Controller/绑定/同步恢复、失败与扩容验收 | 等 W2 共享入口全绿并经统筹核对，再发送 |
| 原 W1/W3/W4 | 暂停新实现，保留已有分支和成果 | 如 W5 复现具体新问题，再定点派活 |

[本轮验收](../../reports/COORDINATOR-R16J-REVIEW.md)关闭 W1 report 和 W2 实际 backend 读回两项；只收口 W2 的具体剩余路径，不重开旧认证/Home/GPU/SHA。统一形状仍见 [协议](../SSD-TASK-WIRE-R16H.md)，补充明确现有 Runtime 的 `evidence` 包络及字符串备份代次。

共享入口：

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-native-smoke.py \
  --storage-ref 6821385 --policy-ref <W2最新已提交ref> --runtime-ref 8e8cc05
```

必须有 Runtime ref、没有 skip、编译成功且真实目标通过；日志中的原生绑定和同步持久化断言也要实际执行。fixture 为本机合成，不等于物理挂载/内核限额已验证。没有本轮 root/现场部署授权；只使用 /data SSD、排除系统盘、保留 Home/用户工作区/旧数据。
