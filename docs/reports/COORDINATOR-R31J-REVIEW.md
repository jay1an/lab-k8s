# R31J复核：原入口修复通过，身份冲突与缺字段仍需关闭

2026-12-01。读取原W2产品`3fbc81e`/报告`a72383a`及原W3产品`9fb6e06`/报告`15e921e`；本轮不合入未完全验收的产品，不构建/导入/部署、不操作真实集群/账号/库/NAS或运行工作区。

## 已通过

实际Policy准入响应已包含完整注册Home的claim、UID/GID/class，经真实HTTPProvider/StrictProvider能拒错误容器UID/GID和未挂Home。完整Handler.Review批准Home+只读models，并且实际调用Policy一次。上轮四项目标全部通过。

追加注册边界确认：缺Home UID拒绝、Longhorn缺class拒绝、旧NFS空class及owner确定性claim允许。以上保持接受，不重做CLI/观测/前端/公共PV或旧矩阵。

## 两个残留

1. **W2：登记身份冲突仍allow。** 合成`home_identities`已注册31031:31031，将同一owner的Home行改成31032:31032后，真实`POST /internal/v1/admission/decide`仍返回`allow=true`，并把冲突值作为可信约束。`Store.Decide`新增检查仅确认指针非nil，没有与不可变身份核对。不能把已有binding/reservation的owner检查当成Home POSIX身份一致性检查。
2. **W3：缺可信Home字段仍allow。** 从本次真实允许答复逐项移除`constraints.home_claim`、`home_uid`、`home_gid`，经真实HTTPProvider/StrictProvider和完整Handler.Review，三个目标均仍被允许。StrictProvider没有要求Home事实，homeViolations缺claim提前返回，零UID/GID则跳过对比；R31J只改前置阶段未关闭这一项。旧NFS允许空class不等于可以缺claim/UID/GID。

当前复现入口：

```bash
python3 /home/jay1an/coder/development/scripts/review/r31j-admission-review.py \
  --policy /home/jay1an/coder/worktrees/w2-round6-auth-evidence \
  --runtime /home/jay1an/coder/worktrees/w3-round6-joint
```

只使用独立回环PG/随机库和合成Kubernetes服务；必需目标实际执行，无skip，测试库及进程已清理。证据位于`target/review-r31j-admission/{review.json,policy.log,runtime.log,actual-home-decision.json}`。新增失败仅上述1个Policy与3个Runtime边界，未放宽旧断言或改worker产品。W5-R31H原报告及脚本保持。

## 下一步与顺序

原W2/W3的R31K短任务可同时发，均沿用现有分支和目录。W2核对不可变身份并保旧NFS；W3拒绝不完整允许答复并保前置安全/合法公共只读正例。最终整链以双方修订一起复测。

W1/W4无任务。W5在双方通过、统筹合流并提供新冻结ref后，仅短复验这条链；此刻不启动新一轮全量验收或发布。现网仍R30K，本地Git提交验收材料，不推main，无新sudo操作。
