# 原W5 R31L：只复验修订后的准入链

现在可开始，仅原W5工作；W1–W4无新任务。沿用原会话/目录，不新worker/子agent/分支/worktree，不自动联系其它会话。统筹已接受并合流W2/W3的R31J、R31K。

## 固定输入与边界

- 中央仓库`/home/jay1an/coder/development`，分支`integration/review-round6-closeout`。
- 完整产品冻结ref：**36bef608e64e4b969c5dfc4fbe3f35ec43ea7a59**。
- 先读`docs/reports/COORDINATOR-R31K-ACCEPTED.md`、原`W5-R31H.md`和`contracts/r31/HANDOFF-R31K.md`。旧报告中的缺口按本次源码独立核对，不改旧报告。
- 不切换/reset中央分支；可只读中央源码，开始/结束确认冻结ref之后产品未被修改。后续仅文档/QA提交正常。
- 只新增自己的验收脚本和报告，不修产品，不root/构建镜像/导入/部署，不连真实账号/Secret/库/集群/NAS，不启停工作区或读取个人文件，不动`.kube/`与他人改动。
- 不重做已过CLI/Portal/遥测/公共PV清单、历轮矩阵或全SHA，不下载工具/镜像。仅短复验本条链。

## 实跑入口

```bash
cd /home/jay1an/coder/development
python3 scripts/review/r31j-admission-review.py \
  --policy /home/jay1an/coder/development \
  --runtime /home/jay1an/coder/development
```

该脚本使用自建回环PG/随机库并清理；真实Policy的admission/decide输出经真实HTTPProvider/StrictProvider进入Runtime，Kubernetes仅合成HTTP服务。源码覆盖和实际运行不能用手填一份恰好符合预期的Constraints代替；skip不算通过。工具已缓存，无需安装。

## 仅验这些

1. Policy真正admission/decide携带可信Home claim/UID/GID/class；Home与不可变身份冲突拒绝，缺必要事实拒绝；Longhorn无独立identity拒绝。旧NFS可信Home登记在无独立identity/空class时仍可用，不把缺class误当缺身份。
2. 真实回复经过严格消费者和完整Handler.Review，删claim/UID/GID、错容器UID/GID、未挂Home均拒绝；批准完整Home+models只读允许且实际调用Policy。
3. 在已有完整Review fixture上只补少量相邻反例：去掉服务端公共批准、公共PVC引用或mount改可写，最终均拒绝；原独立hostPath/privileged拒绝保持。不要只调StaticViolations就称完整入口通过，也不能靠禁用前置检查、猜名单首项或改判据放行。

统筹已有正反例全通过；独立关注修复是否真的到达最终入口，别重复旧轮次。发现问题给最短复现与责任文件，不自行扩大产品任务。

## 交付

中央`docs/reports/W5-R31L.md`；必要QA仅放`scripts/review/w5-r31l-*`。明确提交自己新增文件，保留他人改动，不推main。报告列固定ref、实际命令/通过失败/skip、最短复现和源码候选结论；与真实NAS挂载、浏览器/TLS、GPU分配、启动耗时实测分开，这些本轮不操作。

无阻断可判本条源码候选通过，交统筹准备更新与联合现场验证；本次验收本身不授权上线或重启用户工作区。
