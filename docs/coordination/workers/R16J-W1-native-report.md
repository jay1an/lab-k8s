# 原W1 修改实际回报方法并通过联合入口

继续72cc051原分支/工作树。中央文档与测试在绝对根`/home/jay1an/coder/development`，本分支没有时直接读绝对路径：

- `docs/reports/COORDINATOR-R16I-REVIEW.md`
- `docs/coordination/workers/ROUND16J-NATIVE-SMOKE.md`
- `docs/coordination/evidence/R16J/backend-report.example.json`

1. **明确修改真正的`services/lab-storage/lab_storage/ssd_client.py::SSDClient.report`**。当前该方法仍无owner_id、随后body.update(payload)，与报告不符；中央`r16i-client-envelope.py.txt`两个直接调用目标都失败。固定身份从task取task_id/owner_id/revision/attempt/lease_id/worker_id；业务payload不能改这些值或status。process当前会返回同值revision，可以删除重复字段或允许相同值，但不同值必须拒绝，避免保护逻辑反而拒绝自己的结果。最终序列化必须含正确owner。
2. backend_evidence继续输出真实project/owner/quota读回和export_state，保持共享JSON形状。不要改回directory_project/export魔法字符串，也不在测试中手工补body。W2改接收器；你对现有读取结果与固定profile一致性负责。
3. 续租已有实际调用，保留并用真实W2接口复验owner/租约；报告网络失败/失租不发布过期结果。profile/NAS挂载真实性仍是上线前置，不把静态mounted=true当已验证真实NAS。
4. 本轮必须用共同脚本跑**双方最新已提交ref**，不再引用旧review-r16h快照，也不把本机handler/随机PG称为现场而跳过。脚本已经负责自有归档与随机库清理。失败看client.log/flow.log继续修到门槛绿，再给报告，不只自己的99项或fake HTTP。
5. 门槛绿后继续与W2完成一次原生sync→实际临时目录发布→全新目录恢复及失败保旧。新手动任务不能因同秒时间戳重复而冲突；任务重放应使用同一已提交结果、不复制第二份。保持用户manifest.json/空目录，sync不带effective额度。

交`docs/reports/W1-R16J.md`，包含共同脚本命令/实际ref/结果目录、原生回报与恢复证据，写清剩余现场项。只改storage/目标测试，不代改W2，不root/SSH/kubectl/真实库/用户文件/新下载/新worker或自动消息。
