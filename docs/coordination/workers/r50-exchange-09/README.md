# R50 第九轮 · 单账号试点前的撤权与备份

四人可并行。先读中央 /home/jay1an/coder/development 下的 AGENTS.md、CONTRIBUTING.md、docs/STATUS.md、docs/reports/COORDINATOR-R50-OFFBOARD.md、scripts/operations/exchange_offboard_trial.py 和 docs/coordination/workers/r50-exchange/fixtures.json。使用各自既有工作树，先核对 git status 和 git log，保留无关修改。只读中央和其他模块，勿切分支、整树同步、sudo、发布、访问真实服务或用户数据。用临时目录、合成身份和本地模拟服务测试。正式开关保持关闭。代码和指定报告分两次本地提交，返回提交号、复现命令、结果、风险、回退。无需等待别的 worker。统筹合流后负责现场验收。

现有 Policy desired-state 是撤权事实来源。复用 storage_id、coder_uuid、nc_uid、posix_uid、generation、claim、pvc_uid、volume_handle 和 namespace。测试合约为 ready 代次 1 到 revoked 代次 2，同事件重放不升代，旧代次不得影响重新授权。仅限受信配置中的单一绑定。任何跨身份、换卷、状态过期、失去控制权都要停止对不确定对象的写操作并报告阻塞。报告分清已执行、待重试及已回读确认。失败不得自动重新授权。不能用测试脚本里的全局构建者禁权、默认账号或固定测试名去操作生产。保留用户文件、PVC/PV、备份、Documents 和其他服务。
