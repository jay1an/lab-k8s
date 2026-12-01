# R31K定向复测通过，已合流，交原W5短复验

2026-12-01。源码候选通过本轮统筹复核；未构建/导入/部署，线上仍R30K，不操作真实库、NAS或用户工作区。

## 接受与合流

| 提供方 | 接受的原提交 | 中央对应 |
| --- | --- | --- |
| W2 R31J | 3fbc81e、a72383a | 4cb9e3b、ea441a6 |
| W2 R31K | 597c04e、ba337fa | aa3d317、061bff3 |
| W3 R31J | 9fb6e06、15e921e | 2bfa110、a209b15 |
| W3 R31K | 99aefb5、2388854 | 793eda5、36bef60 |

完整候选冻结ref：**36bef608e64e4b969c5dfc4fbe3f35ec43ea7a59**。此前R31已验收CLI/遥测/Portal/NAS清单保留，仅补本次准入链；后续验收文档/QA不改变此产品冻结点。

Policy实际准入Decision现在携带可信Home claim、UID/GID、class及volume；Home UID/GID与已有不可变登记冲突拒绝，Longhorn无独立identity拒绝，遗留NFS保留其可信Home登记兼容。没有修改库、配额或用户身份。

Runtime前置独立安全筛选与最终授权分离，使合法只读公共卷能取得Policy决定；最终严格消费者要求Home claim及正UID/GID。缺少这些字段的allow不再被当成无需个人盘；NFS空class仍合法，公共批准与只读要求保持。

## 实际验证

先对两worker树复测，合流后对中央再次执行同一条受影响整链，全部必需目标通过、无skip：

```bash
python3 scripts/review/r31j-admission-review.py \
  --policy /home/jay1an/coder/development \
  --runtime /home/jay1an/coder/development
```

- 真实Policy允许回复带完整注册Home事实；缺Home UID、Longhorn缺class、登记身份冲突拒绝；旧NFS空class及确定性claim兼容通过。
- 实际回复经真实HTTPProvider/StrictProvider，错误容器UID/GID、缺Home挂载被拒。
- 完整Handler.Review对批准Home+models只读允许，实际调用Policy一次。
- 从实际允许答复分别删除home_claim/home_uid/home_gid，完整Handler.Review全部拒绝。

测试仅使用回环私有PG/随机库和合成Kubernetes服务，本次数据库/进程已清理。`target/review-r31j-admission/review.json`为policy=0/runtime=0；原始响应与两模块日志在同目录。另运行W3相邻`go test ./internal/decision ./internal/admission -count=1`通过；decision包本身无独立测试，严格消费者由上述完整链目标覆盖。未重跑旧全平台矩阵或SHA审计。

## 下一步

只将`docs/coordination/workers/R31L-W5-admission-recheck.md`交原W5，现在即可开始。W1–W4无新任务；W5只独立复验本条准入链和少量相邻拒绝/兼容边界，不重做R31H已通过的CLI、前端、遥测和旧轮次。

W5通过后统筹准备更新与现场联合验证；真实NAS公共目录挂载、真实GPU可见性和新冷/热启动均未因本次合成验收而宣称通过。现有运行工作区不自动重启/更新模板。Git仅本地提交，未推main。
