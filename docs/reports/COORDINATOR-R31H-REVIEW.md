# R31H W5未通过：可信Home事实及完整准入入口仍需补接

2026-12-01。已读取W5报告及原始三个QA文件，报告基线15efad4；这些交付此前未提交，统筹保留原内容并将报告/QA随本轮本地提交保存。没有构建、导入、部署、root、真实库/NAS操作或用户工作区启停。

## 已过部分保持

W5实跑producer3/3、完整原r31-review通过，Portal9项及额外GPU显示正例通过；采样格式/时间、GPU异常与0区别、运行卡、历史容量、CLI/PATH、公共PV预绑定均保持接受。没有真实浏览器截图/真实GPU或NAS挂载证明，仍为源码候选。
同owner两工作区独立样本W5未单独覆盖，报告已明确，不把代码推断当已测。本轮先修发现的具体准入链，不重做全部已过部分。

## W5缺口已独立确认

真实Policy的/internal/v1/admission/decide响应只含普通volume_claims和public_volume_claims，没有HomeClaim/UID/GID/class。Runtime.HTTPProvider虽支持折叠顶层Home事实，但这个端点顶层也没有；仅workspace/admit回复有uid/home_claim不能覆盖webhook路径。namespace中Home注解也没有在当前Review中补回这些事实。

W5原fixture只标READY没有完整UID/class。统筹新增更强的合成场景：注册home_identities，Home填齐可信namespace/claim/uid/gid/class/CSI，真实HTTP仍缺事实。实际Policy响应经真实HTTPProvider/StrictProvider喂Runtime后，错UID/GID及完全不挂Home都未命中预期规则。W5原规则测试fallback普通名单首项并不构成强制Home身份的证明，原文件保持未改。

## 同时发现第二个NAS入口问题

Handler.Review真实顺序是：空Constraints的前置静态检查→Policy→带真实Constraints最终检查。
R31公共卷规则现在在第一步就要求PublicVolumeClaims，合法只读models被403，policy_calls=0。
这不是W2补字段能单独解决的：W3须区分独立安全筛选和动态授权，不能跳过安全检查或永久预填批准。

中央补充目标（真实注册Home/真实HTTP/模拟K8s，均只回环）：

| 目标 | 当前结果 |
| --- | --- |
| Policy allow携带已注册Home事实 | FAIL |
| 真实约束拒错误Home UID/GID | FAIL |
| 真实约束强制挂载Home | FAIL |
| 完整Handler.Review批准公共只读卷并实际读取Policy | FAIL（403，calls=0） |

复现：

```bash
python3 scripts/review/r31j-admission-review.py \
  --policy /home/jay1an/coder/development --runtime /home/jay1an/coder/development
```

新runner只建/清理自己随机PG和临时数据，不触生产；不存在PG跳过。证据target/review-r31j-admission/{actual-home-decision.json,policy.log,runtime.log,review.json}。保留W5原target/review-r31-chain/actual-decision.json。

## 只安排原W2/W3

- W2 R31J：把真正可信的Home约束接到admission/decide，必要事实缺失拒绝，保旧NFS兼容。
- W3 R31J：修两阶段检查，合法只读公共卷能取得真实批准，再完整执行Home/公共权限规则。

两份提示词可同时发；W3先修阶段处理，最终整链等W2字段回复。W1/W4不返工。W5等两人合流后仅复验这条链，不重新跑整个历史流程；修好前不发新版上线包或sudo命令。
现网没有本轮变更，不以合成成功宣称NAS公共挂载已可用。相关源码候选仍需收口，Git本地提交不推送main。
