# R50 第十轮联合验收约定

四人并行。先读中央 /home/jay1an/coder/development 下的 AGENTS.md、CONTRIBUTING.md、docs/STATUS.md、docs/reports/COORDINATOR-R50-REVIEW-09.md、本目录自己的任务和 scripts/review/r50/edges09.py、joined09.py。第九轮未合流，在原工作树已有提交上继续，先核对 git status 和 git log，不整树同步、不覆盖他人。中央及其他模块只读，测试仅用自建本地临时数据、模拟服务或独立数据库。不 sudo，不操作真实集群、用户或 NAS，不推送、不启用正式开关。只提交指定目录和自己的报告，代码、报告分两次本地提交。回复提交号、测试结果、未覆盖事项和回退方式。中央复验由统筹执行，不改中央测试。

W2 和 W3 共享新增 JSON 字段 exchange.full_account_disabled，位于 desired-state 的 users[i].exchange 内，布尔型。仅 Keycloak 明确停用这一绑定账号时为 true，普通退组和手工撤销交换盘且身份活跃时为 false。无绑定保持旧结构，旧数据缺字段保持兼容，不得据此推断全账号禁用。保留独立全局账户暂停语义。禁止把存储撤权一律当成账号停用。仍需核对同一身份、代次和卷。
