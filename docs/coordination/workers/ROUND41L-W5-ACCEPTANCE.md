# W5 · R41 固定版本联合验收提示词

沿用原 W5 工作树。固定验收提交为 `6f5808555c77a7c5b9adca994fabf27c87226048`，在中央 `/home/jay1an/coder/development` 的 `integration/review-round6-closeout` 分支上。用同一版本的 Policy、Runtime 和 Portal，测试结果中写完整提交。按隔离验收范围操作，线上仍是 R40，自动停止默认关闭。

## 真实接口与停止

1. 用隔离 PostgreSQL 与 Policy 的 HTTP 接口获取原样 `/internal/v1/gpu/extra-expirations` 和 `/internal/v1/gpu/extra-lease/verify` 响应。通过 Runtime 的 HTTP 接收和核验入口消费，保持 JSON 原样。候选接口的 `gpu_cards` 表示借用卡数。
2. 基础 1 张在额度内可直接启动 A；批准临时 1 张，再启动单卡 B。分别验证 A 仍运行和 A 已停止释放两种情况，B 到期都只收到一次官方工作区停止请求；A 若仍运行则继续运行。加验基础已占时只剩临时 1 张，双卡请求拒绝。
3. 基础空余时，单个双卡工作区用基础 1 张加临时 1 张。候选记借用 1 张，到期只发一次整工作区 stop。检查在 Pod 仍存在时为停止中且保留占用，模拟确认 Pod 退出后才记停止和释放。同批有多个到期借卡构建时分别只停各自构建。
4. 加验借卡确认缺失/为 false、借用计数冲突、续期、旧构建或候选、重复 reconcile。记录实际 stop 次数和目标。核对使用官方停止而非删除端点。用受控 Coder/Pod 观测的案例写为隔离证据；工作区定义、个人盘和实卡回收未现场操作时，注明实测边界。

统筹复跑的工具、隔离 HTTP 样本和日志位于中央 `target/review-r41l-integrated/`。可把该目录复制到中央 `target` 下独立目录，然后用其中 `run.py --policy <W5 工作树>/services/lab-policy --runtime <W5 工作树>/services/lab-runtime` 重新生成样本和日志。记录另行核对的用例及结果。

## 门户

使用同一提交和新域名生产配置。核对实际接口中的基础单卡、借用单卡、基础加临时的双卡，以及当前构建与已释放历史的归属。已经到期显示「已到期」，回收中显示停止中，已释放不显示倒计时和保存进度提示。正好到期与有效期内 5/30 分钟提醒做对照。HTTP 200 空用量响应显示「暂无实时用量采样」。逐卡恢复前后样本在中央 `target/review-gpu-recovery/`，保留「未确认」、未分配和已分配的语义。

## 交付

在 W5 工作树补充 `docs/reports/W5-R41.md`，记录完整 ref、环境、命令、HTTP 样本路径、预期与实际停止次数、释放及页面断言、失败项与现场待验项。保留现有报告历史和本地改动。生产部署另行处理。
