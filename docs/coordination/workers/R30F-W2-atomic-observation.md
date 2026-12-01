# 原 W2 R30F：修观测缺值和部分写入，并固定跨组件契约

沿用原树/分支，从ca82f15/af1012c继续。读中央docs/reports/COORDINATOR-R30-REVIEW.md。
原R30 NFS正例已在中央随机PG跑过无skip；不重做helper/旧矩阵。产品未部署。

1. Usage.UsedBytes目前int64导致缺失/null按0写入，已复现HTTP200及持久0。显式区分缺失/null/
   真实0，缺值拒绝且不写观测；保数字范围、项目、owner/当前卷绑定与权限检查。
2. 先SaveLocation再验证Usage，会出现HTTP409但位置已变。完整请求先验证，再事务原子保存；
   格式/项目/来源/时间等错误和任一数据库写失败均不得部分改变观测。保各自时间单调upsert。
   中央r30-policy-boundaries_test.go的两个新顶层目标须通过，原正例仍通过。
3. 与W1对齐真实producer：volume_name/backend_kind/usage/project_id/source/观测时间，不把
   measurement/source=quota-helper内部结构直接当接收格式。source限定实际支持语义；
   outer observed_at目前未校验/使用，处理冗余字段并同步契约，不能文档必需而实际忽略。
   node已知path未知时明确null或整体不可用的兼容表示，W1/W4三端一致；不捏造路径。
   不以新增通用高权token/exec或公共写入口解决接线。
4. 公共usage字段维持quota下嵌套：usage_status/usage_observed_at/usage_source，并向W4交完整
   /me/home与admin目标详情样例（包含disk_usage unavailable时的coder_agent空样本）。数值和
   采样时间不取Home.updated_at；旧样本/换卷/失败不续期。确认成员权限与Longhorn Agent原路径。

命令：中央scripts/review/r30-run-policy.py --source <你的树>；用自有随机PG，不能skip或连共享库。
再用W1实际生成请求跑最小API合成联调；若W1尚未修好，先交接口修复，报告精确待接项。
小提交与docs/reports/W2-R30F.md，别称已现场生效。不迁移/扩容/改额度/模板/真实库或工作区。
三位可同时修，最终W1 producer→你的API→W4页面；不新worker/自动消息/全矩阵/SHA审计。
