# 原W3：新工具镜像最小env与CronJob归属

沿用 `/home/jay1an/coder/worktrees/w3-round6-joint` 原分支。你 `834cb4b` 的三处CPU修订已在中央543efb8合入，W5真实联合5/5及默认容忍项复测已通过。不要重做这些修订，不再把旧导入/affinity问题作为本轮任务。

中央共同QA `coordination-round15k-qa-v1`；先读中央 `docs/reports/COORDINATOR-R15L-REVIEW.md`，W5报告位于 `/home/jay1an/coder/development/docs/reports/W5-R15L.md`。

## 可立即并行做，不等W2

1. 在实际共享workspace Terraform的dev容器注入 `LAB_WORKSPACE_ID`，只从 `data.coder_workspace.current.id` 得到。不要增加可由成员填写的同名参数，不以用户名/workspace显示名/未可信标签推导。旧缓存CPU镜像应兼容多一个env；保持当前只读根、UID/GID、Home、gate、NSS/CA和Agent启动行为。
2. `objectWorkspaceID` 补CronJob `spec.jobTemplate.spec.template.metadata.labels`可信路径。当前同命名空间CronJob即使属于另一个workspace，也因为漏读而阻塞所有无Pod退账。正确目标：本workspace或不可归属对象阻止本workspace退账；可归属其他workspace的CronJob不阻止目标。缺标签/归属冲突保守处理，不能为了成功退账忽略未知对象。
3. 对受管namespace中不可归属对象导致退账保留，增加可理解的计数/限量日志，便于统筹诊断；别在每扫描为所有集群对象刷屏，不输出token/env/个人路径。缺标签保持拒绝。
4. 目标复测实际模板env表达式及成员不能覆盖；离线Terraform fmt/validate/已有导入相关目标；CronJob own/other/unlabeled与原Deployment、LIST失败、换代保护。W5的 `TestW5CronJobJobTemplateLabelsAreUnattributable` 是旧局限诊断，修复后应以正确own/other语义回归，不把当前错误保留为永久标准。

## GPU消费的时间依赖

现在可先核对现有GPU selector消费者；实际接线等原W2交R15M可执行type_id→可信selector/显存契约及样例，不等它整批测试。不要自行把逻辑type_id直接当硬件label，不能静默换卡。先单独交上述CPU/工具小修commit，GPU接线另交，避免GPU阻塞CPU更新。

交 `docs/reports/W3-R15M.md`，包含准确ref、env来源、目标测试和仍需统筹现场操作。不要运行kubectl/真实账号/DB/Secret、发布线上模板、下载/导入镜像、改Home/NFS/CA/准入owner范围或网关；无root、新worker或自动消息。统筹负责上线，新r15k镜像CLI已由W5验证，不重复下载1.7GB或全套版本smoke。
