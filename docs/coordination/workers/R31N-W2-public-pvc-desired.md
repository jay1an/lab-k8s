# 原W2 R31N：把公共PVC批准接进bulk desired-state

沿用原会话、工作树及分支，不新worker/子agent/分支，不自动联系其它会话。先读中央`docs/coordination/R31N-PUBLIC-PVC-QUOTA.md`和`docs/reports/COORDINATOR-R31M-DEPLOY-PREFLIGHT.md`。你的R31J/K都已验收合流，不返工已过Home身份/准入/观测功能。只做本条及必要契约/测试，本地提交，不推main。

真实A/B Namespace仅给1个Home PVC及相同Home请求容量；新增models/datasets静态PVC各请求1Gi，被ResourceQuota拒绝。Policy的admission Decision已有服务端公共批准，但bulk desired-state未包含它，Runtime无法据此投影配额。

在实际bulk desired-state每个user添加`public_volume_claims`（字符串数组）。必须复用当前Server.PublicVolumeClaims的同一份owner批准配置，不能从数据库预算、Pod标签、模板参数或用户输入重造名单。只固定models/datasets，未批准/缺配置默认空，不跨owner；不把公共请求计入个人Home容量或计算额度。

给W3交字段契约和真实HTTP handler输出的合成JSON；最小用例证明同一配置在Decide和bulk对同owner一致、未批准owner为空。独立随机库/回环，必需目标实际执行，无skip；不写真实库/Secret/集群/账号/NAS，不构建/导入/部署/启停工作区，不改Runtime/前端/模板/Quota。

双方任务可同时发；请先交字段及fixture，W3投影可先做，最终联调等你的实际输出。不重跑旧全量平台、前端或SHA；报告`docs/reports/W2-R31N.md`，列ref、真实字段与实跑结果。W1/W4无任务，W5等统筹合流后只短验新链。
