# R31N：公共PVC配额真实源码链通过，交原W5短验

2026-12-01。已读取W2/W3报告和源码，补上两方尚未一起执行的实际生产者/消费者联调。没有部署、导入、root、真实库/Secret/NAS操作、现场Quota修改或工作区动作。

## 接受与冻结

- W2 `07954f5`、`d09ed5d`合入中央`c0537cc`、`0cf5502`。
- W3 `57beddb`、`de6ffb5`合入中央`c7a39a9`、`c7608b5`。
- 完整源码候选冻结：**c7608b54083355224d88ea1ce55d753dcd06d33c**。

Policy实际bulk handler按owner输出同一服务端批准名单，缺批准返回显式空数组；Runtime已贯通Client→controller.desiredUser→desired.User→最终ResourceQuota。仅有效models/datasets各增加1份PVC和固定1Gi请求计账；Home/旧SSD及停用语义保持，未增加用户个人盘或计算额度。

## 独立实跑

```bash
python3 scripts/review/r31n-quota-review.py \
  --policy /home/jay1an/coder/development \
  --runtime /home/jay1an/coder/development
```

先对两worker树执行，通过后合流，再对中央执行；policy=0/runtime=0，必需目标均实际通过，无skip。

新中央脚本使用自建回环PostgreSQL/随机库，调用真实Policy HTTP handler保存完整desired JSON；Runtime从该原始JSON经真实Client、DesiredState.Validate、实际desiredUser和renderer核对最终quota，未手造另一份消费者fixture：

| 合成账号 | 个人Home | 公共批准 | 最终PVC hard | 最终storage hard |
| --- | --- | --- | --- | --- |
| A | 1Gi | models、datasets | 3 | 3Gi |
| B | 100Gi | models、datasets | 3 | 102Gi |
| C | 1Gi | 空 | 1 | 1Gi |

三者个人Home容量不变；CPU requests/limits=4000m、内存requests/limits=16Gi、pods=2、GPU=0保持同一原预算。另实跑W3三个PublicClaims目标（含单份/重复与无效名、旧SSD相加及停用），以及相邻Home quota目标，通过；policy/desired两个包在该名称过滤下无测试，不将它们计作额外目标通过。

测试库及私有PG进程已清理。证据本机`target/review-r31n-quota/{actual-desired.json,policy.log,runtime.log,review.json}`，只合成身份。此前W5-R31L已通过的准入、CLI、页面与遥测不重跑。

## 下一步

只发原W5 `docs/coordination/workers/R31P-W5-public-pvc-quota.md`，现在可开始，仅短验新配额链。W1–W4无新任务，不新worker/自动消息。W3报告中的“等W2输出”已由上述实际JSON联调关闭。

现场仍旧Quota，故NAS真实server dry-run仍会拒绝；不能把源码通过写成已放通。旧`target/prepare-control-r31m`保留HOLD，**不导入/发布旧包**。W5过后统筹在新目录重建统一包，更新Policy/Runtime并确认实际Quota收敛后，才重新预检及接入公共只读挂载。当前构建器accepted ref仍为旧36bef60，届时更新为本次验收ref，不能现在绕过来源校验或删HOLD。

无新的用户sudo步骤。源码/验收材料本地提交，不推main。
