# 原 W3：只修 W5 验出的执行计划问题

继续原分支。读中央 `docs/reports/W5-R17.md`，基线包 `platform-911bb161`。

1. pre-create拒绝任何预填非null的ssd_space_uuid，清理本次生成产物；binding才消费正常API创建返回的ID。与包内INPUTS.md一致。
2. registration-plan必须用真实Policy路由 `PATCH /api/v2/lab/platform/admin/users/<实际owner UUID>/ssd`，为每个目标owner生成具体请求，不能留占位符或错误的 `/api/v2/admin`。其它注册method/path/body也对照Policy serve.go及实际handler，不凭文档臆造；用本机合成handler正例证明计划可执行。
3. 平台预检明确区分离线结构有效与主机可执行。token/CA/helper跨主机只引用，不能因此宣称可执行；列host验证blockers，deployment_ready保持false直至真实证据齐。不要在统筹机要求远端路径存在而误拒合法离线计划。

新包交 `docs/reports/W3-R17H.md`，只测上述正/负例，不重做镜像/全树SHA/旧业务矩阵。无root/SSH/kubectl/真实数据/部署。然后原W5复验并纠正操作说明，W1/W2/W4暂停。
