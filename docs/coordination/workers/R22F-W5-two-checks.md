# 原W5：W2/W3小修后仅补两点

等W2-R22F/W3-R22F及小ref齐后执行，沿原验收工作树，不新worker、不改产品/未提交他人文件，不sudo/真实API/库/NAS，不重跑原矩阵。

1. 原验收的“selector不变”结论不适用于新增owner。真实3个webhook与2份VAP spec.matchConstraints都只含旧两owner（不是VAPBinding）；只追加Runtime owner会让新A/B不受准入保护。验证W3输出确实给**全部5个selector**做旧owner+A/B的精确并集，保留managed-by/其它约束/CA/Fail规则；正反例覆盖旧/新owner匹配，外人/无owner/基础设施不匹配。不能只看check-owner-append输出或README。
2. W2/W3所有输入/预检/步骤一致：A总4Gi可容纳两个各1000m/2Gi的workspace，B总2Gi/1ws；Home1/2Gi，GPU/scratch0，旧额度不动；先真实账号UUID再追加保护/Namespace/Home，没有步骤循环。

报告 `docs/reports/W5-R22F.md` 写准确ref和两项结果即可。W1 NAS独立备份恢复材料已接受，真实NAS试验由统筹另做，不因此要求W1重写材料或你造现场通过。
